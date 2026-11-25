"""PowerPlan FastAPI app."""
from __future__ import annotations

import asyncio
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

from fastapi import Body, FastAPI, File, Header, HTTPException, UploadFile  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from prometheus_fastapi_instrumentator import Instrumentator  # noqa: E402

from . import flags, messages, orders, sarvam  # noqa: E402

STATIC = Path(__file__).parent / "static"
AUDIO = STATIC / "audio"
AUDIO.mkdir(exist_ok=True)
VENDOR_ID = os.getenv("VENDOR_ID", "sharma-sweets")
VENDOR_TYPE = os.getenv("VENDOR_TYPE", "home_baker")

app = FastAPI(title="PowerPlan")
Instrumentator().instrument(app).expose(app, endpoint="/metrics")


def vflags() -> dict:
    return flags.vendor_flags(VENDOR_ID, VENDOR_TYPE)


async def _surge_delay():
    ms = int(os.getenv("SURGE_DELAY_MS", "0") or 0)
    if ms:
        await asyncio.sleep(ms / 1000)


def _canned_order(text: str) -> dict:
    """Used by load tests (X-Load-Test: 1) so we never burn Sarvam credits."""
    return {
        "customer_name": "LoadTest",
        "items": [{"name": "kaju katli", "qty": 1, "unit": "kg"}],
        "due_date": (date.today() + timedelta(days=2)).isoformat(),
        "due_time": "18:00",
        "customer_language": "hi-IN",
    }


def _ingest(transcript: str, load_test: bool) -> dict:
    data = _canned_order(transcript) if load_test else sarvam.extract_order(transcript)
    oid = orders.create_order(VENDOR_ID, data, transcript, vflags())
    return orders.get_order(oid)


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/flags")
def api_flags():
    return {"vendor": VENDOR_ID, "vendor_type": VENDOR_TYPE, "flagsmith": flags.enabled(), **vflags()}


@app.get("/api/board")
async def api_board():
    await _surge_delay()
    return orders.board(VENDOR_ID, vflags())


@app.post("/api/text-order")
def text_order(payload: dict = Body(...), x_load_test: Optional[str] = Header(None)):
    text = (payload.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "text required")
    try:
        return _ingest(text, bool(x_load_test))
    except sarvam.SarvamError as e:
        raise HTTPException(502, str(e))


@app.post("/api/voice-order")
async def voice_order(file: UploadFile = File(...), x_load_test: Optional[str] = Header(None)):
    audio = await file.read()
    try:
        if x_load_test:
            stt = {"transcript": "(load test)", "language_code": "hi-IN"}
        else:
            stt = await asyncio.to_thread(sarvam.transcribe, audio, file.filename or "note.wav")
        order = await asyncio.to_thread(_ingest, stt["transcript"], bool(x_load_test))
    except sarvam.SarvamError as e:
        raise HTTPException(502, str(e))
    return {**order, "detected_language": stt["language_code"]}


@app.post("/api/orders/{order_id}/notify")
def notify(order_id: int):
    o = orders.get_order(order_id)
    if not o:
        raise HTTPException(404, "no such order")
    cf = flags.customer_flags(o["customer_name"])
    text_en = messages.render(o, cf["tone"])
    lang = o["customer_language"] or "hi-IN"
    if lang.startswith("kn") and not vflags()["kannada_support"]:
        lang = "en-IN"  # language feature gate
    text_local, audio_url = text_en, None
    try:
        text_local = sarvam.translate(text_en, "en-IN", lang) if lang != "en-IN" else text_en
        if cf["voice_replies"]:
            wav = sarvam.tts(text_local, lang)
            (AUDIO / f"{order_id}.wav").write_bytes(wav)
            audio_url = f"/static/audio/{order_id}.wav"
    except sarvam.SarvamError as e:
        raise HTTPException(502, str(e))
    variant = cf["tone"] if o["status"] == "at_risk" else None
    orders.update_order(order_id, variant=variant, audio_url=audio_url)
    return {"text_en": text_en, "text_local": text_local, "audio_url": audio_url,
            "variant": variant, "voice_replies": cf["voice_replies"], "language": lang}


@app.post("/api/orders/{order_id}/accept")
def accept(order_id: int):
    if not orders.get_order(order_id):
        raise HTTPException(404, "no such order")
    orders.update_order(order_id, accepted=1)
    return {"ok": True}


@app.get("/api/experiments")
def api_experiments():
    return orders.experiments()


@app.post("/api/dev/flags")
def dev_flags(payload: dict = Body(...)):
    """Local-only override when no Flagsmith key is configured."""
    if flags.enabled():
        raise HTTPException(403, "Flagsmith is configured; change flags in its dashboard")
    for k, v in payload.items():
        if k in flags.DEFAULTS:
            flags.set_override(k, v)
    return vflags()


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
