"""Optional standard-library client for DeepSeek Chat Completions."""

from __future__ import annotations

import json
import math
import os
import time
import urllib.error
import urllib.request
from collections.abc import Iterable
from urllib.parse import urlsplit


DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"


class DeepSeekError(RuntimeError):
    """The optional external service did not return a usable response."""


class DeepSeekClient:
    """Credentials are read only by an explicit from_env call, never at import."""

    def __init__(self, api_key: str, base_url: str = DEFAULT_BASE_URL, model: str = DEFAULT_MODEL,
                 timeout: float = 120.0, max_retries: int = 3) -> None:
        parsed = urlsplit(base_url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.query or parsed.fragment):
            raise ValueError("DeepSeek requires an HTTPS base URL without credentials, query or fragment")
        if not math.isfinite(timeout) or timeout <= 0 or type(max_retries) is not int or max_retries < 1:
            raise ValueError("Timeout and attempt count must be positive")
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries

    @classmethod
    def from_env(cls) -> DeepSeekClient | None:
        api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        if not api_key:
            return None
        return cls(api_key, os.environ.get("DEEPSEEK_BASE_URL") or DEFAULT_BASE_URL,
                   os.environ.get("DEEPSEEK_MODEL") or DEFAULT_MODEL)

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    def complete(self, messages: Iterable[dict[str, str]], temperature: float = 0.7,
                 max_tokens: int = 4096) -> str:
        if not self.api_key:
            raise DeepSeekError("DEEPSEEK_API_KEY is not configured")
        payload = {"model": self.model, "messages": list(messages), "temperature": temperature,
                   "max_tokens": max_tokens, "stream": False, "thinking": {"type": "disabled"}}
        request = urllib.request.Request(
            self.endpoint, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        # A redirect must never forward the API credential to a different host.
        request.add_unredirected_header("Authorization", f"Bearer {self.api_key}")
        for attempt in range(self.max_retries):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    choice = json.loads(response.read())["choices"][0]
                if choice.get("finish_reason") == "length":
                    raise DeepSeekError("The DeepSeek response was truncated")
                content = choice["message"]["content"]
                if not isinstance(content, str) or not content.strip():
                    raise DeepSeekError("The DeepSeek response was empty")
                return content.strip()
            except urllib.error.HTTPError as exc:
                exc.close()
                if exc.code not in (408, 429) and exc.code < 500:
                    raise DeepSeekError(f"DeepSeek HTTP {exc.code}") from None
                error = f"DeepSeek HTTP {exc.code}"
            except (OSError, urllib.error.URLError):
                error = "DeepSeek connection failed"
            except (KeyError, IndexError, TypeError, AttributeError, ValueError):
                raise DeepSeekError("Unexpected DeepSeek response format") from None
            if attempt + 1 < self.max_retries:
                time.sleep(min(2**attempt, 8))
        raise DeepSeekError(error)
