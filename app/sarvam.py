"""Thin wrappers around Sarvam AI REST APIs (STT, chat, translate, TTS).

NOTE: endpoint paths / model names follow https://docs.sarvam.ai at time of
writing; if Sarvam changes them, only this file needs to change.
"""
from __future__ import annotations

import base64
import json
import os
import re
from datetime import date

import httpx

BASE = "https://api.sarvam.ai"
STT_MODEL = os.getenv("SARVAM_STT_MODEL", "saarika:v2.5")
CHAT_MODEL = os.getenv("SARVAM_CHAT_MODEL", "sarvam-m")
TTS_MODEL = os.getenv("SARVAM_TTS_MODEL", "bulbul:v2")
TRANSLATE_MODEL = os.getenv("SARVAM_TRANSLATE_MODEL", "mayura:v1")
TTS_SPEAKER = os.getenv("SARVAM_TTS_SPEAKER", "anushka")


class SarvamError(RuntimeError):
    pass


def _headers() -> dict:
    key = os.getenv("SARVAM_API_KEY")
    if not key:
        raise SarvamError("SARVAM_API_KEY is not set")
    return {"api-subscription-key": key}


def transcribe(audio: bytes, filename: str = "note.wav") -> dict:
    r = httpx.post(
        f"{BASE}/speech-to-text",
        headers=_headers(),
        files={"file": (filename, audio)},
        data={"model": STT_MODEL, "language_code": "unknown"},
        timeout=60,
    )
    if r.status_code != 200:
        raise SarvamError(f"STT {r.status_code}: {r.text[:200]}")
    j = r.json()
    return {"transcript": j.get("transcript", ""), "language_code": j.get("language_code") or "unknown"}


SYSTEM_PROMPT = """You extract food/gift orders from Indian vendor voice notes (may mix Hindi/English/Kannada/Tamil).
Return ONLY JSON: {{"customer_name": str|null, "items":[{{"name": str, "qty": number, "unit": str}}],
"due_date": "YYYY-MM-DD"|null, "due_time": "HH:MM"|null, "notes": str|null,
"customer_language": "<BCP-47 like hi-IN>"}}
Today is {today}. Resolve relative dates ("Friday", "kal", "parso") to absolute dates.
Use unit "kg", "piece", "hamper" or "people" (catering headcount)."""


def _parse_json(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)  # sarvam-m may emit reasoning
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("no JSON object in model output")
    return json.loads(text[start : end + 1])


def _chat(messages: list[dict]) -> str:
    r = httpx.post(
        f"{BASE}/v1/chat/completions",
        headers={**_headers(), "Content-Type": "application/json"},
        json={"model": CHAT_MODEL, "messages": messages, "temperature": 0.1},
        timeout=60,
    )
    if r.status_code != 200:
        raise SarvamError(f"chat {r.status_code}: {r.text[:200]}")
    return r.json()["choices"][0]["message"]["content"]


def extract_order(transcript: str, today: date | None = None) -> dict:
    today = today or date.today()
    msgs = [
        {"role": "system", "content": SYSTEM_PROMPT.format(today=today.isoformat())},
        {"role": "user", "content": transcript},
    ]
    out = _chat(msgs)
    try:
        return _parse_json(out)
    except Exception:
        msgs += [{"role": "assistant", "content": out}, {"role": "user", "content": "Return valid JSON only."}]
        return _parse_json(_chat(msgs))


def translate(text: str, src: str, tgt: str) -> str:
    if src == tgt:
        return text
    r = httpx.post(
        f"{BASE}/translate",
        headers={**_headers(), "Content-Type": "application/json"},
        json={
            "input": text,
            "source_language_code": src,
            "target_language_code": tgt,
            "model": TRANSLATE_MODEL,
            "mode": "formal",
        },
        timeout=30,
    )
    if r.status_code != 200:
        raise SarvamError(f"translate {r.status_code}: {r.text[:200]}")
    return r.json().get("translated_text", text)


def tts(text: str, lang: str) -> bytes:
    r = httpx.post(
        f"{BASE}/text-to-speech",
        headers={**_headers(), "Content-Type": "application/json"},
        json={
            "text": text[:500],
            "target_language_code": lang,
            "speaker": TTS_SPEAKER,
            "model": TTS_MODEL,
        },
        timeout=60,
    )
    if r.status_code != 200:
        raise SarvamError(f"tts {r.status_code}: {r.text[:200]}")
    audios = r.json().get("audios") or []
    if not audios:
        raise SarvamError("tts returned no audio")
    return base64.b64decode(audios[0])
