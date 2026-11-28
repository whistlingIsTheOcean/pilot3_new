import json
import os
from collections.abc import Mapping
from urllib.request import Request, urlopen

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
        key = os.environ.get("PILOT_SEARCH_API_KEY")
        if not key:
            return None
        return cls(
            api_key=key,
            base_url=os.environ.get("PILOT_SEARCH_API_BASE_URL", "https://models.sjtu.edu.cn/api/v1"),
            model=os.environ.get("PILOT_SEARCH_CHAT_MODEL", "deepseek-chat"),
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
