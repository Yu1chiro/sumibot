"""Klien Gemini REST (async, tanpa SDK)."""
import asyncio
from dataclasses import dataclass

import aiohttp

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


@dataclass
class Result:
    ok: bool
    text: str
    status: int = 200


def _friendly(status: int, msg: str) -> str:
    low = msg.lower()
    if status in (401, 403) or (status == 400 and "api key" in low):
        return "API key Gemini bermasalah. Admin bisa ganti lewat `/sumi apikey`."
    if status == 404:
        return "Model Gemini tidak ditemukan. Admin bisa ganti lewat `/sumi model`."
    if status == 429:
        return "Kuota Gemini habis / terlalu cepat. Coba lagi nanti."
    if status >= 500:
        return "Server Gemini lagi sibuk, coba lagi sebentar."
    return f"Gemini error ({status}): {msg[:150]}"


def _parse(data: dict) -> Result:
    block = (data.get("promptFeedback") or {}).get("blockReason")
    if block:
        return Result(False, "Pesan itu diblokir filter keamanan Gemini.", 200)
    cands = data.get("candidates") or []
    if not cands:
        return Result(False, "Gemini tidak mengembalikan jawaban.", 200)
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    if not text:
        return Result(False, "Gemini tidak mengembalikan jawaban.", 200)
    return Result(True, text, 200)


async def generate(session, api_key, model, system, contents,
                   max_tokens=600, temperature=0.8) -> Result:
    if not api_key:
        return Result(False, "API key Gemini belum diisi. Admin: `/sumi apikey`.", 0)
    payload = {
        "contents": contents,
        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
    }
    if system:
        payload["system_instruction"] = {"parts": [{"text": system}]}
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

    for attempt in range(3):
        try:
            async with session.post(URL.format(model=model), json=payload, headers=headers) as resp:
                try:
                    data = await resp.json(content_type=None)
                except Exception:
                    data = {}
                if resp.status == 200:
                    return _parse(data if isinstance(data, dict) else {})
                err = data.get("error") if isinstance(data, dict) else None
                msg = (err or {}).get("message", f"HTTP {resp.status}")
                if resp.status in (429, 500, 502, 503, 504) and attempt < 2:
                    await asyncio.sleep(2 * (attempt + 1))
                    continue
                return Result(False, _friendly(resp.status, msg), resp.status)
        except asyncio.TimeoutError:
            if attempt < 2:
                continue
            return Result(False, "Gemini timeout, coba lagi sebentar.", 0)
        except aiohttp.ClientError as e:
            return Result(False, f"Gagal konek ke Gemini: {e}", 0)
    return Result(False, "Gemini tidak merespons.", 0)