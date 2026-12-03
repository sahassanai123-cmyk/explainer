"""Google Gemini TTS (Google AI Studio key), used for the Studio's preview voice.

    python gemini_tts.py "<text>" out.wav     quick test with the profile's voice

The key is GEMINI_API_KEY: an environment variable or a Windows user variable (the Studio's
settings save it there). Gemini returns no word timings, so callers place the words themselves.
The free tier allows only a few requests a day, so the preview asks once for the whole script.
"""
import base64
import json
import os
import struct
import sys
import urllib.error
import urllib.request
from pathlib import Path

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
MODELS = "https://generativelanguage.googleapis.com/v1beta/models"
VAR = "GEMINI_API_KEY"


def user_var(name):
    """An environment variable, else the Windows user variable of that name (set after this
    program started, so not in os.environ yet)."""
    value = os.environ.get(name)
    if value or sys.platform != "win32":
        return value
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def api_key():
    return user_var(VAR)


class GeminiError(RuntimeError):
    pass


def _post(body, key, timeout=180):
    req = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        if e.code == 429:
            raise GeminiError("Gemini: ใช้โควตาฟรีวันนี้หมดแล้ว (429)") from None
        raise GeminiError(f"Gemini HTTP {e.code}: {detail}") from None


def check_key(key):
    """True when Google accepts the key (lists models; costs nothing)."""
    req = urllib.request.Request(MODELS, headers={"x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=20):
            return True
    except urllib.error.HTTPError as e:
        if e.code in (400, 401, 403):
            return False
        raise


def _wav_from_pcm(pcm, rate=24000):
    head = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
    return head + b"data" + struct.pack("<I", len(pcm)) + pcm


def speak(text, out_wav, voice="Charon", model="gemini-3.8-flash-tts", style=None):
    """Read text aloud into out_wav (24 kHz mono 16-bit)."""
    key = api_key()
    if not key:
        raise GeminiError(f"{VAR} is not set")
    part = {"type": "text", "text": text}
    if style:
        part["annotations"] = [{"type": "speech_metadata", "style": style}]
    body = {"model": model, "input": [{"type": "user_input", "content": [part]}],
            "response_format": {"type": "audio"}, "generation_config": {"speech_config": [{"voice": voice}]}}
    data = _post(body, key)
    audio = [c for s in data.get("steps", []) if s.get("type") == "model_output"
             for c in s.get("content", []) if c.get("type") == "audio"]
    if not audio:
        raise GeminiError("Gemini returned no audio: " + json.dumps(data)[:300])
    raw = base64.b64decode(audio[-1]["data"])
    mime = audio[-1].get("mime_type") or audio[-1].get("mimeType") or ""
    if raw[:4] != b"RIFF":  # headerless PCM (audio/l16)
        rate = 24000
        if "rate=" in mime:
            rate = int(mime.split("rate=")[1].split(";")[0])
        raw = _wav_from_pcm(raw, rate)
    Path(out_wav).write_bytes(raw)
    return out_wav


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from common import load_profile
    cfg = load_profile()["tts"].get("gemini", {})
    speak(sys.argv[1], sys.argv[2], cfg.get("voice", "Charon"), cfg.get("model", "gemini-3.8-flash-tts"), cfg.get("style"))
    print("wrote", sys.argv[2])
