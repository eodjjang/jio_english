from __future__ import annotations

import json
import logging
import os
import random
import re
import secrets
from datetime import date
from pathlib import Path

from jio_english.config import Settings
from jio_english.gemini_util import generate_text, generate_until_valid
from jio_english.youtube_ingest import resolve_script_raw

logger = logging.getLogger(__name__)


def _read_prompt(project_root: Path, name: str) -> str:
    return (project_root / "prompts" / name).read_text(encoding="utf-8").strip()


def _load_word_pool(project_root: Path) -> list[str]:
    path = project_root / "data" / "b1_high_frequency_pool.txt"
    words: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        words.append(s.lower())
    if len(words) < 20:
        raise ValueError(f"Word pool too small: {path}")
    return words


def _rng_for_words() -> random.Random:
    seed_raw = os.environ.get("JIO_WORD_SEED", "").strip()
    rng = random.Random()
    if seed_raw:
        try:
            rng.seed(int(seed_raw))
        except ValueError:
            rng.seed(seed_raw)
    else:
        rng.seed(secrets.randbits(64))
    return rng


def _pick_ten_lemmas(pool: list[str], rng: random.Random) -> list[str]:
    return rng.sample(pool, 10)


def _parse_json_object(text: str) -> dict:
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", s)
        s = re.sub(r"\s*```\s*$", "", s)
    return json.loads(s)


_KOREAN_RE = re.compile(r"[\u3131-\u318E\uAC00-\uD7A3]")


def _has_korean(s: str) -> bool:
    return _KOREAN_RE.search(s) is not None


def _lemma_in_english_text(lemma: str, text: str) -> bool:
    return (
        re.search(r"(?<![A-Za-z0-9_’'-])" + re.escape(lemma) + r"(?![A-Za-z0-9_’'-])", text, re.IGNORECASE)
        is not None
    )


def _validate_worksheet_v1(obj: dict, required_lemmas: list[str]) -> tuple[bool, str]:
    if not isinstance(obj, dict):
        return False, "not_a_dict"
    words = obj.get("words")
    pairs = obj.get("dialogue_pairs")
    ex1, ex2, ex3 = obj.get("exercise_1"), obj.get("exercise_2"), obj.get("exercise_3")
    inter = obj.get("interpretations")
    if not isinstance(words, list) or len(words) != 10:
        return False, "words_len"
    if not isinstance(pairs, list) or len(pairs) != 10:
        return False, "pairs_len"
    if not isinstance(inter, list) or len(inter) != 10:
        return False, "interpretations_len"
    for field in (ex1, ex2, ex3):
        if not isinstance(field, str) or len(field.strip()) < 10:
            return False, "exercise_empty"

    req = [x.lower() for x in required_lemmas]
    for i, w in enumerate(words):
        if not isinstance(w, dict):
            return False, f"word_row_{i}_not_dict"
        lemma = str(w.get("lemma", "")).strip().lower()
        if lemma != req[i]:
            return False, f"lemma_mismatch_row_{i}:{lemma}!={req[i]}"
        for k in ("pos_ko", "meaning_ko", "pronunciation_ko"):
            v = w.get(k)
            if not isinstance(v, str) or not v.strip():
                return False, f"missing_{k}_{i}"

    for i, pair in enumerate(pairs):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            return False, f"pair_shape_{i}"
        a, b = str(pair[0]).strip(), str(pair[1]).strip()
        if len(a) < 3 or len(b) < 3:
            return False, f"pair_too_short_{i}"
        if _has_korean(a) or _has_korean(b):
            return False, f"pair_has_korean_{i}"
        blob = f"{a} {b}"
        if not _lemma_in_english_text(req[i], blob):
            return False, f"lemma_missing_in_pair_{i}:{req[i]}"

    for i, line in enumerate(inter):
        if not isinstance(line, str) or len(line.strip()) < 4:
            return False, f"interpretation_weak_{i}"
    return True, "ok"


def _worksheet_to_dialogue_tts_md(pairs: list[list[str]]) -> str:
    """Edge TTS가 A/B 교대로 읽도록 최소 마크다운."""
    lines = [
        "## STEP 2 — Short dialogue",
        "### Dialogue",
    ]
    for a, b in pairs:
        lines.append(f"A: {a}")
        lines.append(f"B: {b}")
    lines.append("")
    lines.append("### STEP2_Korean_Only")
    lines.append("(워크시트 해석은 worksheet.json 참고)")
    lines.append("")
    lines.append("<<<STRUCTURE_OK>>>")
    return "\n".join(lines)


def _worksheet_to_dialogue_readable_md(data: dict) -> str:
    """사람이 읽기 쉬운 전체 워크시트 마크다운(대략 DOCX 순서)."""
    lines: list[str] = ["# 지오 영어 — 데일리 워크시트", ""]
    lines.append("## 📗 STEP 1: 오늘의 마스터 단어장")
    lines.append("소리 내어 읽으면서 뜻을 머릿속에 찰칵! 저장해 봐!")
    lines.append("")
    lines.append("| 번호 | 영어 단어 | 품사 | 뜻 +1 | 발음 표기 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for i, w in enumerate(data["words"], start=1):
        lines.append(
            f"| {i} | {w['lemma']} | {w['pos_ko']} | {w['meaning_ko']} | {w['pronunciation_ko']} |"
        )
    lines.append("")
    lines.append("## 🎮 STEP 2: 꿀잼 짧은 대화 (English Only)")
    lines.append("지오가 좋아하는 스타일이야! 한글 없이 영어로만 멈추지 말고 쭉 읽어보자!")
    lines.append("")
    for a, b in data["dialogue_pairs"]:
        left, right = str(a).strip(), str(b).strip()
        lines.append(f"{left} / {right}")
    lines.append("")
    lines.append(data["exercise_1"])
    lines.append("")
    lines.append(data["exercise_2"])
    lines.append("")
    lines.append(data["exercise_3"])
    lines.append("")
    lines.append("## [STEP 2 대화 해석]")
    for line in data["interpretations"]:
        lines.append(line)
    lines.append("")
    return "\n".join(lines)


def _validate_b1_script_v1(text: str) -> tuple[bool, str]:
    m = re.search(r"<<<WORD_COUNT:(\d+)>>>", text)
    if m:
        n = int(m.group(1))
    else:
        body = re.sub(r"<<<WORD_COUNT:\d+>>>", "", text).strip()
        n = len(re.findall(r"\b[\w’'-]+\b", body))
    if n < 220 or n > 340:
        return False, f"word_count_out_of_band:{n}"
    return True, "ok"


def _gemini(settings: Settings, system: str, user: str) -> str:
    return generate_text(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        system_instruction=system,
        user_prompt=user,
    )


def run_phase1(settings: Settings, project_root: Path, run_dir: Path) -> dict:
    """
    설계서 Phase 1 실행.
    산출물: worksheet.json, dialogue.md, dialogue_restructured.md, script_raw.txt, script_b1.txt, metadata.json(부분 갱신)
    """
    run_dir.mkdir(parents=True, exist_ok=True)
    meta_path = run_dir / "metadata.json"
    meta: dict = {"phase": 1, "steps": {}}

    pool = _load_word_pool(project_root)
    rng = _rng_for_words()
    picked = _pick_ten_lemmas(pool, rng)

    system_ws = _read_prompt(project_root, "system_worksheet_json.txt")
    intro = _read_prompt(project_root, "worksheet_user_intro.txt")
    picked_block = "\n".join(f"{i}. {w}" for i, w in enumerate(picked, start=1))

    b1_template = _read_prompt(project_root, "b1_polish.txt")

    def build_u_ws(feedback: str | None) -> str:
        base = intro.replace("{picked_words_block}", picked_block)
        base = (
            f"오늘 날짜는 {date.today().isoformat()} 입니다.\n\n"
            + base
            + "\n\n"
            + "참고: 일상 회화에서 매우 자주 쓰이는 상위 빈도층(대략 상위 20%)에 해당하는 실용 어휘와, "
            "B1 학습용 핵심 1,000단어권을 바탕으로 한 짧은 대화 100문장 스타일의 리듬을 목표로 한다.\n"
        )
        return base if not feedback else f"{base}\n\n{feedback}"

    def validate_ws(text: str) -> tuple[bool, str]:
        try:
            obj = _parse_json_object(text)
        except (json.JSONDecodeError, ValueError) as exc:
            return False, f"json_parse:{exc}"
        return _validate_worksheet_v1(obj, picked)

    raw_ws = generate_until_valid(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        system_instruction=system_ws,
        build_user_prompt=build_u_ws,
        validate=validate_ws,
        max_rounds=3,
    )
    worksheet = _parse_json_object(raw_ws)
    worksheet["picked_lemmas"] = picked
    worksheet["schema_version"] = 1

    (run_dir / "worksheet.json").write_text(
        json.dumps(worksheet, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (run_dir / "dialogue.md").write_text(_worksheet_to_dialogue_readable_md(worksheet), encoding="utf-8")
    (run_dir / "dialogue_restructured.md").write_text(
        _worksheet_to_dialogue_tts_md(worksheet["dialogue_pairs"]),
        encoding="utf-8",
    )
    meta["steps"]["1-1"] = {"ok": True, "picked_lemmas": picked}
    meta["steps"]["1-2"] = {"ok": True, "note": "worksheet_only_no_gemini"}

    search_query = _gemini(
        settings,
        "YouTube 검색 쿼리만 한 줄로 출력한다. TED-Ed 또는 교육용 영상 위주, 중1~2 영어 설명.",
        "중1~2가 이해하기 좋은 짧은 영어 강의 영상을 찾기 위한 YouTube 검색어를 한국어/영어 섞여도 되나 12단어 이내로 한 줄만.",
    ).strip().splitlines()[0][:120]

    script_raw, ymeta = resolve_script_raw(settings, project_root, run_dir, search_query=search_query)
    (run_dir / "script_raw.txt").write_text(script_raw, encoding="utf-8")
    meta["steps"]["1-3"] = {"ok": True, **ymeta}

    b1_user = b1_template.replace("{script_raw}", script_raw)

    def build_u4(feedback: str | None) -> str:
        return b1_user if not feedback else f"{b1_user}\n\n{feedback}"

    script_b1 = generate_until_valid(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        system_instruction="너는 CEFR B1 편집자다. 길이와 난이도 지시를 지킨다.",
        build_user_prompt=build_u4,
        validate=_validate_b1_script_v1,
        max_rounds=3,
    )
    (run_dir / "script_b1.txt").write_text(script_b1, encoding="utf-8")
    meta["steps"]["1-4"] = {"ok": True}

    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Phase 1 완료: %s", run_dir)
    return meta


def merge_metadata(run_dir: Path, patch: dict) -> None:
    meta_path = run_dir / "metadata.json"
    base = {}
    if meta_path.exists():
        base = json.loads(meta_path.read_text(encoding="utf-8"))
    base.update(patch)
    meta_path.write_text(json.dumps(base, ensure_ascii=False, indent=2), encoding="utf-8")
