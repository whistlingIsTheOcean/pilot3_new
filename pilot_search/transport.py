import json
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class DataSourceError(RuntimeError):
    """An upstream service could not provide a usable response."""


def get_json(endpoint, params, *, accept, timeout, source):
    request = Request(
        f"{endpoint}?{urlencode(params)}",
        headers={"Accept": accept, "User-Agent": "AI3602-PilotProject/1.0"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            data = json.load(response)
    except (HTTPException, OSError, ValueError) as error:
        raise DataSourceError(f"{source} 请求失败: {error}") from error
    if not isinstance(data, dict):
        raise DataSourceError(f"{source} 返回了无法识别的结果")
    return data
