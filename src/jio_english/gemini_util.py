from __future__ import annotations

import time
from typing import Callable

from google import genai
from google.genai import types


def generate_text(
    *,
    api_key: str,
    model: str,
    system_instruction: str,
    user_prompt: str,
    max_attempts: int = 3,
    sleep_seconds: float = 1.5,
) -> str:
    """Gemini 호출. 네트워크/일시 오류 시 최대 max_attempts회 재시도합니다."""

    client = genai.Client(api_key=api_key)
    last_err: Exception | None = None
    config = types.GenerateContentConfig(system_instruction=system_instruction)

    for attempt in range(1, max_attempts + 1):
        try:
            response = client.models.generate_content(
                model=model,
                contents=user_prompt,
                config=config,
            )
            text = response.text
            if text:
                return text
            fb = response.prompt_feedback
            raise RuntimeError(f"Empty Gemini response. prompt_feedback={fb!r}")
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt < max_attempts:
                time.sleep(sleep_seconds * attempt)
                continue
            raise RuntimeError(f"Gemini failed after {max_attempts} attempts: {exc}") from exc

    raise RuntimeError(str(last_err))


def generate_until_valid(
    *,
    api_key: str,
    model: str,
    system_instruction: str,
    build_user_prompt: Callable[[str | None], str],
    validate: Callable[[str], tuple[bool, str]],
    max_rounds: int = 3,
) -> str:
    """
    build_user_prompt(feedback: str | None) -> user_prompt
    validate(text) -> (ok, reason)
    """
    feedback: str | None = None
    last_reason = "unknown"
    last_text = ""

    for _ in range(max_rounds):
        user_prompt = build_user_prompt(feedback)
        last_text = generate_text(
            api_key=api_key,
            model=model,
            system_instruction=system_instruction,
            user_prompt=user_prompt,
        )
        ok, reason = validate(last_text)
        if ok:
            return last_text
        last_reason = reason
        feedback = f"검증 실패: {reason}. 요구사항을 정확히 만족하도록 전체 출력을 다시 작성하세요."

    raise ValueError(f"Validation failed after {max_rounds} rounds: {last_reason}. Last output head: {last_text[:200]!r}")
