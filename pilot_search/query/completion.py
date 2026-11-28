import json
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from pilot_search.query.campus import campus_settings
from pilot_search.transport import DataSourceError


_thinking = ContextVar("deepseek_thinking", default=False)


@contextmanager
def thinking_mode(enabled):
    token = _thinking.set(enabled)
    try:
        yield
    finally:
        _thinking.reset(token)


class JsonCompletion:
    """Server-side adapter for the configured OpenAI-compatible endpoint."""

    def __init__(self, *, api_key, base_url, model="deepseek-chat", timeout=30):
        self.api_key = api_key
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.timeout = timeout
        self.supports_thinking = urlparse(base_url).hostname == "api.deepseek.com"

    @classmethod
    def from_environment(cls):
        settings = campus_settings()
        if settings is None:
            return None
        return cls(
            api_key=settings.api_key, base_url=settings.base_url, model=settings.model,
        )

    def __call__(self, system: str, payload: Mapping[str, object]) -> dict:
        thinking_enabled = _thinking.get() and self.supports_thinking
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system + "\nReturn only a valid JSON object."},
                {"role": "user", "content": json.dumps(dict(payload), ensure_ascii=False)},
            ],
            "response_format": {"type": "json_object"},
            "max_tokens": 8192 if thinking_enabled else 1200,
        }
        if self.supports_thinking:
            body["thinking"] = {"type": "enabled" if thinking_enabled else "disabled"}
        if thinking_enabled:
            body["reasoning_effort"] = "high"
        else:
            body["temperature"] = 0
        request = Request(
            self.endpoint,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urlopen(request, timeout=max(self.timeout, 90) if thinking_enabled else self.timeout) as response:
                envelope = json.load(response)
            choice = envelope["choices"][0]
            if choice.get("finish_reason") == "length":
                raise ValueError("incomplete response")
            output = json.loads(choice["message"]["content"])
        except (OSError, KeyError, IndexError, TypeError, ValueError) as error:
            raise DataSourceError("论文助手的模型接口暂时无法返回有效 JSON") from error
        if not isinstance(output, dict):
            raise DataSourceError("论文助手收到的模型响应缺少 JSON 对象")
        return output
