# Bounded execution of trusted, internally rendered programs only.

import os
import subprocess
import sys
import time
import uuid

from .config import ROOT


MAX_GENERATED_CODE_BYTES = 2_000_000
MAX_GENERATED_OUTPUT_BYTES = 1_000_000
DEFAULT_GENERATED_PROGRAM_TIMEOUT_SECONDS = 45.0


class GeneratedProgramError(ValueError):
    """A generated program could not be safely executed or parsed."""


def _execute_verified_python(
    code: str,
    label: str,
    *,
    timeout_seconds: float = DEFAULT_GENERATED_PROGRAM_TIMEOUT_SECONDS,
    max_output_bytes: int = MAX_GENERATED_OUTPUT_BYTES,
) -> str:
    """Run canonical generated code in a bounded subprocess.

    stdout/stderr go to regular temporary files to avoid named-pipe capture
    limitations in the Windows harness. This improves timeout and resource
    handling, but is not an OS security sandbox. Do not pass arbitrary code.
    """
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    if max_output_bytes < 1:
        raise ValueError("max_output_bytes must be positive")
    if not isinstance(code, str):
        raise TypeError("code must be str")
    if len(code.encode("utf-8")) > MAX_GENERATED_CODE_BYTES:
        raise GeneratedProgramError(f"{label}: generated code exceeds size limit")

    scratch_root = ROOT / ".tmp" / "generated-execution"
    scratch_root.mkdir(parents=True, exist_ok=True)
    temp_dir = scratch_root / f"fjsp-generated-{uuid.uuid4().hex}"
    # Path.mkdir inherits the project directory ACL. TemporaryDirectory on
    # Windows forces a restrictive 0700 ACL that can conflict with managed
    # workspace policies.
    temp_dir.mkdir()
    script_path = temp_dir / "generated.py"
    stdout_path = temp_dir / "stdout.bin"
    stderr_path = temp_dir / "stderr.bin"
    try:
        script_path.write_text(code, encoding="utf-8")
        environment = os.environ.copy()
        # Do not leak API credentials or profile/session variables to the child.
        for key in list(environment):
            upper_key = key.upper()
            if any(token in upper_key for token in (
                "API_KEY", "TOKEN", "SECRET", "PASSWORD", "DSH_",
                "DEEPSEEK", "HF_", "OPENAI_",
            )):
                environment.pop(key, None)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONIOENCODING"] = "utf-8"
        environment["OMP_NUM_THREADS"] = "1"
        environment["OPENBLAS_NUM_THREADS"] = "1"
        environment["MKL_NUM_THREADS"] = "1"

        started = time.monotonic()
        try:
            with stdout_path.open("wb") as stdout_file, stderr_path.open("wb") as stderr_file:
                process = subprocess.Popen(
                    [sys.executable, "-B", str(script_path)],
                    cwd=temp_dir,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout_file,
                    stderr=stderr_file,
                    env=environment,
                    shell=False,
                )
                while process.poll() is None:
                    if time.monotonic() - started > timeout_seconds:
                        process.kill()
                        process.wait()
                        raise TimeoutError(
                            f"{label}: generated program exceeded "
                            f"{timeout_seconds:g}s wall-clock timeout"
                        )
                    if stdout_path.stat().st_size + stderr_path.stat().st_size > max_output_bytes:
                        process.kill()
                        process.wait()
                        raise GeneratedProgramError(
                            f"{label}: generated program exceeded output size limit "
                            f"({max_output_bytes} bytes)"
                        )
                    time.sleep(0.05)
                if stdout_path.stat().st_size + stderr_path.stat().st_size > max_output_bytes:
                    raise GeneratedProgramError(
                        f"{label}: generated program exceeded output size limit "
                        f"({max_output_bytes} bytes)"
                    )
        except (TimeoutError, GeneratedProgramError):
            raise
        except OSError as exc:
            raise GeneratedProgramError(f"{label}: failed to start child: {exc}") from exc

        stdout = stdout_path.read_bytes()
        stderr = stderr_path.read_bytes()
        if process.returncode != 0:
            details = stderr[:4000].decode("utf-8", errors="replace").strip()
            raise GeneratedProgramError(
                f"{label}: generated program exited {process.returncode}"
                + (f": {details}" if details else "")
            )
        if stderr.strip():
            details = stderr[:4000].decode("utf-8", errors="replace").strip()
            raise GeneratedProgramError(f"{label}: generated program wrote stderr: {details}")
        return stdout.decode("utf-8", errors="strict")
    finally:
        # Remove only files and the uniquely-created directory owned here.
        for path in (script_path, stdout_path, stderr_path):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            temp_dir.rmdir()
        except OSError:
            pass
