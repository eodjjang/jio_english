from __future__ import annotations

import logging
import re
from pathlib import Path
from urllib.parse import quote_plus

from jio_english.config import Settings

logger = logging.getLogger(__name__)


def _extract_video_ids_from_hrefs(html: str) -> list[str]:
    ids: list[str] = []
    for m in re.finditer(r"watch\?v=([0-9A-Za-z_-]{11})", html):
        vid = m.group(1)
        if vid not in ids:
            ids.append(vid)
    return ids


def _fetch_transcript_text(video_id: str) -> str:
    """youtube-transcript-api 1.x (`fetch` / `list`)."""
    from youtube_transcript_api import YouTubeTranscriptApi

    api = YouTubeTranscriptApi()
    last_err: Exception | None = None

    for langs in (["en"], ["en-US"], ["en-GB"]):
        try:
            tr = api.fetch(video_id, languages=langs)
            return " ".join(s.text for s in tr).replace("\n", " ")
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            continue

    try:
        tr = api.fetch(video_id)
        return " ".join(s.text for s in tr).replace("\n", " ")
    except Exception as exc:  # noqa: BLE001
        last_err = exc

    raise RuntimeError(f"No transcript: {last_err!r}")


def fetch_script_via_playwright(
    settings: Settings,
    *,
    search_query: str,
    screenshot_path: Path | None = None,
) -> tuple[str, dict]:
    """
    Chrome 프로필 + Playwright로 YouTube 검색 후 상위 후보의 자막을 가져옵니다.
    """
    from playwright.sync_api import sync_playwright

    if not settings.chrome_user_data_dir:
        raise ValueError("CHROME_USER_DATA_DIR is not set")

    user_data = str(settings.chrome_user_data_dir.resolve())
    url = f"https://www.youtube.com/results?search_query={quote_plus(search_query)}"
    meta: dict = {"url": url, "user_data_dir": user_data}

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=user_data,
            channel="chrome",
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
        )
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=120_000)
            page.wait_for_timeout(2500)
            html = page.content()
            if screenshot_path:
                screenshot_path.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshot_path), full_page=False)

            ids = _extract_video_ids_from_hrefs(html)
            meta["candidate_video_ids"] = ids[:8]
            last_err: Exception | None = None
            for vid in ids[:5]:
                try:
                    text = _fetch_transcript_text(vid)
                    meta["video_id"] = vid
                    return text, meta
                except Exception as exc:  # noqa: BLE001
                    last_err = exc
                    continue
            raise RuntimeError(f"No transcript available for top results: {last_err!r}")
        finally:
            context.close()


def load_backup_script(project_root: Path) -> str:
    p = project_root / "prompts" / "backup_script_en.txt"
    return p.read_text(encoding="utf-8").strip()


def resolve_script_raw(
    settings: Settings,
    project_root: Path,
    run_dir: Path,
    *,
    search_query: str,
) -> tuple[str, dict]:
    """
    1-3: Playwright+자막 시도. 실패 시 백업 스크립트로 대체(설계서 스킵 정책).
    """
    meta: dict = {"step": "1-3", "used_backup": False}
    if not settings.chrome_user_data_dir:
        logger.warning("CHROME_USER_DATA_DIR 비어 있음 → 백업 스크립트 사용")
        text = load_backup_script(project_root)
        meta["used_backup"] = True
        meta["reason"] = "no_chrome_profile"
        return text, meta

    try:
        text, pw_meta = fetch_script_via_playwright(
            settings,
            search_query=search_query,
            screenshot_path=run_dir / "youtube_results.png",
        )
        meta.update(pw_meta)
        if len(text.strip()) < 500:
            raise ValueError(f"Transcript too short: {len(text)} chars")
        return text, meta
    except Exception as exc:  # noqa: BLE001
        logger.warning("YouTube 스크립트 추출 실패 → 백업 사용: %s", exc)
        meta["used_backup"] = True
        meta["reason"] = repr(exc)
        return load_backup_script(project_root), meta
