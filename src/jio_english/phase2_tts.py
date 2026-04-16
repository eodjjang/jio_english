from __future__ import annotations

import asyncio
import logging
import re
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)

_SILENCE_MS = 4000
_EDGE_CHUNK_CHARS = 2800


def _ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def _strip_step2_korean_block(markdown: str) -> str:
    if "### STEP2_Korean_Only" in markdown:
        return markdown.split("### STEP2_Korean_Only", 1)[0].rstrip()
    return markdown


def _remove_korean_sections(markdown: str) -> str:
    """### Korean ... 다음 ### 또는 ## 전까지 제거."""
    return re.sub(
        r"### Korean\s*\n.*?(?=\n### |\n## |\Z)",
        "",
        markdown,
        flags=re.DOTALL,
    )


def _dialogue_utterances(markdown: str) -> list[str]:
    """A:/B: 대사 줄만 순서대로 추출(한글 섹션 제외)."""
    body = _remove_korean_sections(_strip_step2_korean_block(markdown))
    utter: list[str] = []
    for line in body.splitlines():
        m = re.match(r"^[AB]:\s*(.+)$", line.strip())
        if m:
            utter.append(m.group(1).strip())
    return utter


def _fallback_dialogue_plain(markdown: str) -> str:
    """대사 추출 실패 시: 헤더·한글 블록을 줄인 영어 위주 텍스트."""
    t = _remove_korean_sections(_strip_step2_korean_block(markdown))
    lines = []
    for line in t.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("<<<"):
            continue
        if re.match(r"^[\u3131-\u318E\uAC00-\uD7A3]", s):
            continue
        lines.append(s)
    return "\n".join(lines).strip()


def _clean_script_for_tts(script: str) -> str:
    s = re.sub(r"<<<WORD_COUNT:\d+>>>", "", script)
    s = re.sub(r"<<<[^>]+>>>", "", s)
    return s.strip()


def _chunk_text(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text] if text else []
    parts: list[str] = []
    buf: list[str] = []
    n = 0
    for para in re.split(r"\n\s*\n", text):
        p = para.strip()
        if not p:
            continue
        if n + len(p) + 2 > max_chars and buf:
            parts.append("\n\n".join(buf))
            buf = [p]
            n = len(p)
        else:
            buf.append(p)
            n += len(p) + 2
    if buf:
        parts.append("\n\n".join(buf))
    return parts


async def _edge_save(text: str, out_mp3: Path, voice: str) -> None:
    import edge_tts

    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    com = edge_tts.Communicate(text, voice)
    await com.save(str(out_mp3))


def _run_edge_sync(text: str, out_mp3: Path, voice: str) -> None:
    asyncio.run(_edge_save(text, out_mp3, voice))


def _concat_mp3s_with_silence(paths: list[Path], out_path: Path, silence_ms: int) -> None:
    from pydub import AudioSegment

    silence = AudioSegment.silent(duration=silence_ms)
    combined: AudioSegment | None = None
    for p in paths:
        seg = AudioSegment.from_file(str(p), format="mp3")
        combined = seg if combined is None else combined + silence + seg
    if combined is None:
        raise ValueError("no segments to concat")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    combined.export(str(out_path), format="mp3")


def build_dialogue_mp3(
    dialogue_markdown: str,
    out_mp3: Path,
    *,
    voice_a: str,
    voice_b: str,
) -> None:
    utter = _dialogue_utterances(dialogue_markdown)
    if not utter:
        text = _fallback_dialogue_plain(dialogue_markdown)
        if not text:
            raise ValueError("No speakable dialogue text for TTS")
        _run_edge_sync(text, out_mp3, voice_a)
        return

    if _ffmpeg_available() and len(utter) > 1:
        tmp_root = out_mp3.parent / "_tts_parts_dialogue"
        tmp_root.mkdir(parents=True, exist_ok=True)
        try:
            part_paths: list[Path] = []
            for i, u in enumerate(utter):
                voice = voice_a if i % 2 == 0 else voice_b
                p = tmp_root / f"part_{i:03d}.mp3"
                _run_edge_sync(u, p, voice)
                part_paths.append(p)
            _concat_mp3s_with_silence(part_paths, out_mp3, _SILENCE_MS)
        finally:
            shutil.rmtree(tmp_root, ignore_errors=True)
    else:
        if len(utter) > 1 and not _ffmpeg_available():
            logger.warning(
                "ffmpeg이 PATH에 없어 대화문 MP3는 발화 사이 4초 묵음 없이 한 파일로 합칩니다. "
                "묵음을 넣으려면 ffmpeg을 설치하세요."
            )
        joined = "\n\n".join(utter)
        _run_edge_sync(joined, out_mp3, voice_a)


def build_script_mp3(script_text: str, out_mp3: Path, *, voice: str) -> None:
    text = _clean_script_for_tts(script_text)
    if not text:
        raise ValueError("Empty script for TTS")

    chunks = _chunk_text(text, _EDGE_CHUNK_CHARS)
    if len(chunks) == 1:
        _run_edge_sync(chunks[0], out_mp3, voice)
        return

    if not _ffmpeg_available():
        logger.warning(
            "ffmpeg이 없어 긴 스크립트를 한 번에 읽습니다(일부만 들릴 수 있음). "
            "긴 분할+묵음은 ffmpeg 필요."
        )
        _run_edge_sync(text[:_EDGE_CHUNK_CHARS], out_mp3, voice)
        return

    tmp_root = out_mp3.parent / "_tts_parts_script"
    tmp_root.mkdir(parents=True, exist_ok=True)
    try:
        part_paths: list[Path] = []
        for i, ch in enumerate(chunks):
            p = tmp_root / f"part_{i:03d}.mp3"
            _run_edge_sync(ch, p, voice)
            part_paths.append(p)
        _concat_mp3s_with_silence(part_paths, out_mp3, _SILENCE_MS)
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
