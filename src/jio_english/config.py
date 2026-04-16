from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    gemini_model: str
    desktop_output_path: Path
    chrome_user_data_dir: Path | None


def _require(name: str) -> str:
    v = os.environ.get(name, "").strip()
    if not v:
        raise ValueError(f"Missing required environment variable: {name}")
    return v


def _optional_path(name: str) -> Path | None:
    v = os.environ.get(name, "").strip()
    if not v:
        return None
    return Path(v).expanduser()


def load_settings(project_root: Path) -> Settings:
    # Windows 사용자/시스템 환경 변수가 이미 있으면 .env 값으로 덮어쓰지 않음
    load_dotenv(project_root / ".env", override=False)

    desktop = Path(
        os.environ.get("DESKTOP_OUTPUT_PATH", "").strip()
        or (Path.home() / "Desktop" / "지오 영어_영빈")
    ).expanduser()

    return Settings(
        gemini_api_key=_require("GEMINI_API_KEY"),
        gemini_model=os.environ.get("GEMINI_MODEL", "gemini-3-flash-preview").strip(),
        desktop_output_path=desktop,
        chrome_user_data_dir=_optional_path("CHROME_USER_DATA_DIR"),
    )
