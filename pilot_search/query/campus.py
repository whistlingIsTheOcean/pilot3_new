import json
import os
from dataclasses import dataclass, field
from pathlib import Path


CAMPUS_BASE_URL = "https://models.sjtu.edu.cn/api/v1"
CAMPUS_MODEL = "deepseek-chat"
PROJECT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class CampusSettings:
    api_key: str = field(repr=False)
    base_url: str = CAMPUS_BASE_URL
    model: str = CAMPUS_MODEL


def campus_settings():
    """Resolve credentials on the backend from the environment or a private config file."""
    key = os.environ.get("PILOT_SEARCH_API_KEY", "").strip()
    if key:
        return CampusSettings(
            key, os.environ.get("PILOT_SEARCH_API_BASE_URL", CAMPUS_BASE_URL),
            os.environ.get("PILOT_SEARCH_CHAT_MODEL", CAMPUS_MODEL),
        )

    configured_path = os.environ.get("PILOT_SEARCH_CAMPUS_CONFIG")
    paths = (Path(configured_path).expanduser(),) if configured_path else (
        PROJECT / "campus-api.local.json", Path.home() / ".pilot-search" / "campus-api.local.json",
    )
    for path in paths:
        if not path.is_file():
            continue
        try:
            key = json.loads(path.read_text(encoding="utf-8-sig"))["api_key"]
            if not isinstance(key, str) or not key.strip():
                raise ValueError("empty api_key")
        except (OSError, KeyError, TypeError, ValueError) as error:
            raise ValueError("校内模型配置缺少有效的 api_key") from error
        return CampusSettings(key.strip())
    return None
