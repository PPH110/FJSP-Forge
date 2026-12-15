"""Minimal DeepSeek Chat Completions client using only the standard library."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Iterable


DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"


class DeepSeekError(RuntimeError):
    """Raised when a DeepSeek request cannot be completed."""


class DeepSeekClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = DEFAULT_BASE_URL,
        model: str = DEFAULT_MODEL,
        timeout: float = 120.0,
        max_retries: int = 3,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries

    @classmethod
    def from_env(cls) -> "DeepSeekClient | None":
        api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        if not api_key:
            return None
        return cls(
            api_key=api_key,
            base_url=os.environ.get("DEEPSEEK_BASE_URL", DEFAULT_BASE_URL),
            model=os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL),
        )

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    def complete(
        self,
        messages: Iterable[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> str:
        if not self.api_key:
            raise DeepSeekError("DEEPSEEK_API_KEY is not configured")

        payload = {
            "model": self.model,
            "messages": list(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
            # The generation task does not need a long reasoning trace.
            "thinking": {"type": "disabled"},
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            request = urllib.request.Request(
                self.endpoint,
                data=data,
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(
                    request, timeout=self.timeout
                ) as response:
                    body = response.read().decode("utf-8")
                parsed = json.loads(body)
                choices = parsed.get("choices") or []
                if not choices:
                    raise DeepSeekError(f"No choices returned: {body[:300]}")
                choice = choices[0]
                if choice.get("finish_reason") == "length":
                    raise DeepSeekError(
                        "DeepSeek response was truncated by max_tokens"
                    )
                content = (choice.get("message") or {}).get("content")
                if not isinstance(content, str) or not content.strip():
                    raise DeepSeekError(
                        f"Empty DeepSeek content: {body[:300]}"
                    )
                return content.strip()
            except urllib.error.HTTPError as exc:
                error_body = ""
                try:
                    error_body = exc.read().decode("utf-8", errors="replace")
                except Exception:
                    pass
                last_error = DeepSeekError(
                    f"DeepSeek HTTP {exc.code}: {error_body[:500]}"
                )
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = DeepSeekError(f"DeepSeek request failed: {exc}")
            except DeepSeekError as exc:
                last_error = exc

            if attempt + 1 < self.max_retries:
                time.sleep(min(2**attempt, 8))

        raise last_error or DeepSeekError("DeepSeek request failed")
