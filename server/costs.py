"""Optional usage-based cost estimate using user-supplied rates."""

from __future__ import annotations

import os
from typing import Any


RATE_KEYS = (
    "STT_USD_PER_MINUTE",
    "LLM_INPUT_USD_PER_MILLION_TOKENS",
    "LLM_OUTPUT_USD_PER_MILLION_TOKENS",
    "TTS_USD_PER_MILLION_CHARACTERS",
)


def estimate_usd(usage: dict[str, Any]) -> float | None:
    try:
        rates = [float(os.environ[key]) for key in RATE_KEYS]
    except (KeyError, ValueError):
        return None
    if any(rate < 0 for rate in rates):
        return None
    entries = usage.get("model_usage", [])
    if not isinstance(entries, list) or not entries:
        return None
    stt_minutes = llm_input = llm_output = tts_chars = 0.0
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        label = f"{entry.get('provider', '')}/{entry.get('model', '')}".lower()
        if "transcribe" in label or "speech-to-text" in label:
            stt_minutes += float(entry.get("audio_duration") or 0) / 60
            seen.add("stt")
        elif "inworld-tts" in label:
            tts_chars += float(entry.get("characters_count") or 0)
            seen.add("tts")
        elif "gpt-5-mini" in label:
            llm_input += float(entry.get("input_tokens") or 0)
            llm_output += float(entry.get("output_tokens") or 0)
            seen.add("llm")
    if seen != {"stt", "llm", "tts"}:
        return None
    cost = stt_minutes * rates[0] + llm_input / 1_000_000 * rates[1] + llm_output / 1_000_000 * rates[2] + tts_chars / 1_000_000 * rates[3]
    return round(cost, 6)
