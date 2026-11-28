import json
from collections.abc import Mapping
from urllib.request import Request, urlopen

from pilot_search.query.campus import campus_settings
from pilot_search.transport import DataSourceError


class JsonCompletion:
    """Server-side adapter for the campus OpenAI-compatible endpoint."""

    def __init__(self, *, api_key, base_url, model="deepseek-chat", timeout=30):
        self.api_key = api_key
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.timeout = timeout

    @classmethod
    def from_environment(cls):
        settings = campus_settings()
        if settings is None:
            return None
        return cls(
            api_key=settings.api_key, base_url=settings.base_url, model=settings.model,
        )

    def __call__(self, system: str, payload: Mapping[str, object]) -> dict:
        request = Request(
            self.endpoint,
            data=json.dumps({
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system + "\nReturn only a valid JSON object."},
                    {"role": "user", "content": json.dumps(dict(payload), ensure_ascii=False)},
                ],
                "response_format": {"type": "json_object"},
                "max_tokens": 1200,
                "temperature": 0,
            }, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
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
