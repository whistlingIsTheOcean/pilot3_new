import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse


CAMPUS_BASE_URL = "https://models.sjtu.edu.cn/api/v1"
CAMPUS_MODEL = "deepseek-chat"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-flash"
PROJECT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class CampusSettings:
    api_key: str = field(repr=False)
    base_url: str = DEEPSEEK_BASE_URL
    model: str = DEEPSEEK_MODEL


def campus_settings():
    """Resolve credentials on the backend from the environment or a private config file."""
    key = os.environ.get("PILOT_SEARCH_API_KEY", "").strip()
    if key:
        return CampusSettings(
            key, os.environ.get("PILOT_SEARCH_API_BASE_URL", DEEPSEEK_BASE_URL),
            os.environ.get("PILOT_SEARCH_CHAT_MODEL", DEEPSEEK_MODEL),
        )

    configured_path = os.environ.get("PILOT_SEARCH_CAMPUS_CONFIG")
    paths = (Path(configured_path).expanduser(),) if configured_path else (
        PROJECT / "campus-api.local.json", Path.home() / ".pilot-search" / "campus-api.local.json",
    )
    for path in paths:
        if not path.is_file():
            continue
        try:
            config = json.loads(path.read_text(encoding="utf-8-sig"))
            key = config["api_key"]
            if not isinstance(key, str) or not key.strip():
                raise ValueError("empty api_key")
            base_url = config.get("base_url", CAMPUS_BASE_URL)
            host = urlparse(base_url).hostname
            if host not in {"api.deepseek.com", "models.sjtu.edu.cn"} or urlparse(base_url).scheme != "https":
                raise ValueError("invalid model endpoint")
            default_model = DEEPSEEK_MODEL if host == "api.deepseek.com" else CAMPUS_MODEL
            model = config.get("model", default_model)
            if not isinstance(model, str) or not model.strip():
                raise ValueError("empty model")
        except (OSError, KeyError, TypeError, ValueError) as error:
            raise ValueError("模型配置缺少有效的 API 密钥、接口地址或模型名") from error
        return CampusSettings(key.strip(), base_url, model.strip())
    return None
