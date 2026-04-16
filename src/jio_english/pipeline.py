from __future__ import annotations

import logging
import shutil
import traceback
from datetime import date, datetime
from pathlib import Path

from jio_english.config import Settings, load_settings
from jio_english.phase1_content import merge_metadata, run_phase1
from jio_english.phase2_rpa import run_phase2

logger = logging.getLogger(__name__)


def _step(msg: str) -> None:
    """더블클릭 실행 시 콘솔에서 진행을 바로 볼 수 있게 stdout에도 출력."""
    print(msg, flush=True)
    logger.info(msg)


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _project_root_from_here(here: Path) -> Path:
    return here.resolve().parent.parent.parent


def escalate(settings: Settings, *, run_dir: Path, failure_step: str, error: BaseException) -> None:
    """실패 시 run 산출물을 바탕화면 폴더로 복사하고(유실 방지), 원인을 로그에 남깁니다."""
    settings.desktop_output_path.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = settings.desktop_output_path / f"escalation_{stamp}"
    try:
        shutil.copytree(run_dir, dest, dirs_exist_ok=True)
    except Exception as exc:  # noqa: BLE001
        logger.error("에스컬레이션 복사 실패: %s", exc)

    tb = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    logger.error(
        "에스컬레이션: 단계=%s 오류=%r 복사_시도=%s 원본=%s\n%s",
        failure_step,
        error,
        dest,
        run_dir,
        tb,
    )


def run_daily(project_root: Path | None = None) -> int:
    _configure_logging()
    here = Path(__file__).resolve()
    root = project_root or _project_root_from_here(here)

    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = root / "runs" / f"run_{run_id}"
    run_dir.mkdir(parents=True, exist_ok=False)

    production_date = date.today().isoformat()

    try:
        _step("[1/4] 설정 로드 중…")
        settings = load_settings(root)
    except Exception as exc:  # noqa: BLE001
        logger.exception("설정 로드 실패(.env 확인): %s", exc)
        return 1

    try:
        _step("[2/4] Phase 1 — 대화문·YouTube 스크립트·B1 윤문 (Gemini, 수 분 소요 가능)…")
        p1 = run_phase1(settings, root, run_dir)
        merge_metadata(run_dir, {"phase1": p1})

        _step("[3/4] Phase 2 — MP3·학습지 docx 생성 (Edge TTS 등)…")
        p2 = run_phase2(settings, run_dir, production_date)
        merge_metadata(run_dir, {"phase2": p2})

        _step(f"[4/4] 끝. 산출 폴더: {run_dir}")
        logger.info("완료. run_dir=%s", run_dir)
        return 0
    except Exception as exc:  # noqa: BLE001
        logger.exception("파이프라인 실패: %s", exc)
        try:
            merge_metadata(run_dir, {"failed": True, "error": repr(exc)})
        except Exception:  # noqa: BLE001
            pass
        escalate(settings, run_dir=run_dir, failure_step="pipeline", error=exc)
        return 1
