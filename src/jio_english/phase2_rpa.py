from __future__ import annotations

import json
import logging
import os
import re
import shutil
from pathlib import Path

from docx import Document

from jio_english.config import Settings
from jio_english.phase2_tts import build_dialogue_mp3, build_script_mp3

logger = logging.getLogger(__name__)


def _env_truthy(name: str) -> bool:
    v = os.environ.get(name, "").strip().lower()
    return v in ("1", "true", "yes", "y", "on")


def _try_print_docx_windows(docx_path: Path) -> tuple[bool, str]:
    """
    Windows 기본 연결(대개 Microsoft Word)로 '인쇄' 동사 실행.
    Word가 설치되어 있고 .docx 연결이 되어 있어야 하며, Word 설정에 따라
    대화 상자가 뜨거나 바로 스풀러로 보내질 수 있다.
    """
    if os.name != "nt":
        return False, "not_windows"
    path = docx_path.resolve()
    if not path.is_file():
        return False, "file_missing"
    try:
        os.startfile(str(path), "print")  # type: ignore[attr-defined]
    except OSError as exc:
        return False, str(exc)
    return True, "ok"


def _append_multiline_paragraphs(doc: Document, text: str) -> None:
    for line in text.splitlines():
        doc.add_paragraph(line)


def _strip_script_meta_for_docx(script: str) -> str:
    """TTS와 동일하게 <<<WORD_COUNT:…>>> 등 메타 줄 제거(phase2_tts._clean_script_for_tts와 동일)."""
    s = re.sub(r"<<<WORD_COUNT:\d+>>>", "", script)
    s = re.sub(r"<<<[^>]+>>>", "", s)
    return s.strip()


def build_worksheet_docx(
    *,
    worksheet: dict,
    script_b1: str,
    production_date: str,
    out_path: Path,
) -> None:
    """첨부 학습지(100문장 스타일)와 유사한 DOCX."""
    doc = Document()

    doc.add_paragraph("📗 STEP 1: 오늘의 마스터 단어장")
    doc.add_paragraph("소리 내어 읽으면서 뜻을 머릿속에 찰칵! 저장해 봐!")

    table = doc.add_table(rows=1 + 10, cols=5)
    hdr = table.rows[0].cells
    headers = ["번호", "영어 단어", "품사", "뜻 +1", "발음 표기"]
    for i, h in enumerate(headers):
        hdr[i].text = h

    words: list[dict] = worksheet["words"]
    for idx, w in enumerate(words, start=1):
        row = table.rows[idx].cells
        row[0].text = str(idx)
        row[1].text = str(w.get("lemma", ""))
        row[2].text = str(w.get("pos_ko", ""))
        row[3].text = str(w.get("meaning_ko", ""))
        row[4].text = str(w.get("pronunciation_ko", ""))

    doc.add_paragraph("")
    doc.add_paragraph("🎮 STEP 2: 꿀잼 짧은 대화 (English Only)")
    doc.add_paragraph("지오가 좋아하는 스타일이야! 한글 없이 영어로만 멈추지 말고 쭉 읽어보자!")
    doc.add_paragraph("")

    for a, b in worksheet["dialogue_pairs"]:
        left, right = str(a).strip(), str(b).strip()
        doc.add_paragraph(f"{left} / {right}")

    doc.add_paragraph("")
    _append_multiline_paragraphs(doc, str(worksheet["exercise_1"]))
    doc.add_paragraph("")
    _append_multiline_paragraphs(doc, str(worksheet["exercise_2"]))
    doc.add_paragraph("")
    _append_multiline_paragraphs(doc, str(worksheet["exercise_3"]))
    doc.add_paragraph("")
    doc.add_paragraph("[STEP 2 대화 해석]")
    for line in worksheet["interpretations"]:
        doc.add_paragraph(str(line))

    doc.add_page_break()
    doc.add_paragraph(f"🎧 MP3 ({production_date}_2.mp3) 청취 대본")
    doc.add_paragraph("위 음성 파일과 동일한 B1 강연 스크립트입니다.")
    doc.add_paragraph("")
    script_body = _strip_script_meta_for_docx(script_b1)
    if script_body:
        _append_multiline_paragraphs(doc, script_body)
    else:
        doc.add_paragraph("(스크립트가 비어 있습니다.)")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))


def build_learning_docx_legacy(*, title: str, dialogue_md: str, script_b1: str, out_path: Path) -> None:
    """구버전 산출물(마크다운 덤프)용."""
    doc = Document()
    doc.add_heading(title, level=0)
    doc.add_heading("대화문", level=1)
    for line in dialogue_md.splitlines():
        doc.add_paragraph(line)
    doc.add_page_break()
    doc.add_heading("강연 스크립트 (B1)", level=1)
    for line in script_b1.splitlines():
        doc.add_paragraph(line)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))


def run_phase2(settings: Settings, run_dir: Path, production_date: str) -> dict:
    """
    Phase 2: 학습지 docx + Edge TTS 기반 MP3(_1 대화, _2 스크립트).
    """
    worksheet_path = run_dir / "worksheet.json"
    dialogue_path = run_dir / "dialogue_restructured.md"
    if not dialogue_path.exists():
        dialogue_path = run_dir / "dialogue.md"
    script_path = run_dir / "script_b1.txt"

    dialogue_md = dialogue_path.read_text(encoding="utf-8")
    script_b1 = script_path.read_text(encoding="utf-8")

    desktop = settings.desktop_output_path
    desktop.mkdir(parents=True, exist_ok=True)

    voice_a = os.environ.get("TTS_VOICE_DIALOGUE_A", "en-US-GuyNeural").strip()
    voice_b = os.environ.get("TTS_VOICE_DIALOGUE_B", "en-US-JennyNeural").strip()
    voice_script = os.environ.get("TTS_VOICE_SCRIPT", "en-US-AriaNeural").strip()

    mp3_1_name = f"{production_date}_1.mp3"
    mp3_2_name = f"{production_date}_2.mp3"
    docx_name = f"{production_date}_학습자료.docx"

    local_mp3_1 = run_dir / mp3_1_name
    local_mp3_2 = run_dir / mp3_2_name
    local_docx = run_dir / docx_name

    build_dialogue_mp3(dialogue_md, local_mp3_1, voice_a=voice_a, voice_b=voice_b)
    build_script_mp3(script_b1, local_mp3_2, voice=voice_script)

    if worksheet_path.exists():
        worksheet = json.loads(worksheet_path.read_text(encoding="utf-8"))
        build_worksheet_docx(
            worksheet=worksheet,
            script_b1=script_b1,
            production_date=production_date,
            out_path=local_docx,
        )
    else:
        build_learning_docx_legacy(
            title="지오 영어 — 데일리 학습자료",
            dialogue_md=dialogue_md,
            script_b1=script_b1,
            out_path=local_docx,
        )

    shutil.copy2(local_mp3_1, desktop / mp3_1_name)
    shutil.copy2(local_mp3_2, desktop / mp3_2_name)
    shutil.copy2(local_docx, desktop / docx_name)

    desktop_docx = desktop / docx_name
    print_status = "disabled"
    if _env_truthy("JIO_AUTO_PRINT"):
        ok, reason = _try_print_docx_windows(desktop_docx)
        if ok:
            print_status = "requested"
            logger.info("자동 인쇄 요청: %s (Windows 'print' 동사)", desktop_docx)
        else:
            print_status = f"failed:{reason}"
            logger.warning("자동 인쇄 실패 (%s): %s", reason, desktop_docx)
    else:
        logger.info(
            "학습지 docx 저장 완료. 자동 인쇄를 쓰려면 Windows에서 JIO_AUTO_PRINT=1 설정."
        )

    return {
        "mp3_dialogue_local": str(local_mp3_1),
        "mp3_script_local": str(local_mp3_2),
        "mp3_dialogue_desktop": str(desktop / mp3_1_name),
        "mp3_script_desktop": str(desktop / mp3_2_name),
        "docx_local": str(local_docx),
        "docx_desktop": str(desktop / docx_name),
        "print": print_status,
    }
