"""The settings dialog: Claude Code, the ElevenLabs and Gemini keys, the Claude model."""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

from core import channel_defaults, ENGINE, read_json_text, run, SKILL, STUDIO, write_json
from common import load_profile
import gemini_tts


# ---------------------------------------------------------------- Claude Code

def claude_exe():
    found = shutil.which("claude")
    if found:
        return found
    # the copy the Claude desktop app keeps for its Code tab
    hits = glob.glob(os.path.expandvars(r"%LOCALAPPDATA%\Claude-Data\*\claude-code\*\*\claude.exe"))
    hits.sort(key=lambda p: [int(x) if x.isdigit() else 0 for x in re.split(r"[.\\/]", p)])
    return hits[-1] if hits else None


def claude_status():
    exe = claude_exe()
    if not exe:
        return {"found": False, "loggedIn": False}
    code, out = run(exe, "auth", "status", cwd=STUDIO)
    info = read_json_text(out) or {}
    return {"found": True, "path": exe, "loggedIn": bool(info.get("loggedIn")),
            "email": info.get("email"), "plan": info.get("subscriptionType")}


def claude_login():
    """Sign-in runs in its own console window: it opens the browser, and the user pastes the
    code back into that window. Nothing here sees the account details."""
    exe = claude_exe()
    if not exe:
        raise RuntimeError("ไม่พบ Claude Code")
    subprocess.Popen([exe, "auth", "login"], cwd=STUDIO,
                     creationflags=subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0)


# ---------------------------------------------------------------- ElevenLabs key

def eleven_key():
    sys.path.insert(0, str(ENGINE))
    from tts import api_key
    return api_key()


class LimitedKey(RuntimeError):
    """The key works but may not read the account (no "User: read" permission)."""


def eleven_usage(key):
    """Remaining credits for a key, or raises with ElevenLabs' message."""
    req = urllib.request.Request("https://api.elevenlabs.io/v1/user/subscription", headers={"xi-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        detail = read_json_text(e.read().decode("utf-8", "replace")) or {}
        msg = (detail.get("detail") or {}).get("message") if isinstance(detail.get("detail"), dict) else None
        if msg and "missing the permission" in msg:
            raise LimitedKey(msg)
        raise RuntimeError(f"ElevenLabs ตอบ {e.code}: {msg or 'คีย์ไม่ถูกต้องหรือไม่มีสิทธิ์อ่านข้อมูลบัญชี'}")
    used, limit = d.get("character_count", 0), d.get("character_limit", 0)
    return {"tier": d.get("tier"), "used": used, "limit": limit, "left": max(0, limit - used),
            "resets": d.get("next_character_count_reset_unix")}


def eleven_state():
    key = eleven_key()
    state = {"set": bool(key), "masked": f"…{key[-4:]}" if key else None}
    if key:
        try:
            state["usage"] = eleven_usage(key)
        except LimitedKey:
            state["note"] = "ดูเครดิตคงเหลือไม่ได้ เพราะคีย์นี้ไม่ได้เปิดสิทธิ์ User (read) ถ้าอยากเห็นเครดิต ให้เปิดสิทธิ์นี้ที่ elevenlabs.io"
        except Exception as e:
            state["error"] = str(e)
    return state


def save_eleven_key(key):
    """Kept where tts.py looks for it: a Windows user variable (and this process's environment)."""
    key = key.strip()
    if key:
        try:
            eleven_usage(key)  # refuse a key ElevenLabs does not accept
        except LimitedKey:
            pass  # a working key that just may not read the account
    os.environ.pop("ELEVENLABS_API_KEY", None)
    if key:
        os.environ["ELEVENLABS_API_KEY"] = key
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
            if key:
                winreg.SetValueEx(k, "ELEVENLABS_API_KEY", 0, winreg.REG_SZ, key)
            else:
                try:
                    winreg.DeleteValue(k, "ELEVENLABS_API_KEY")
                except FileNotFoundError:
                    pass
    return eleven_state()


def gemini_state():
    key = gemini_tts.api_key()
    limit = load_profile()["tts"].get("gemini", {}).get("daily_limit", gemini_tts.DAILY_LIMIT)
    return {"set": bool(key), "masked": f"…{key[-4:]}" if key else None, "usage": gemini_tts.usage(limit)}


def save_gemini_key(key):
    """The preview voice's Google AI Studio key, kept as the Windows user variable GEMINI_API_KEY."""
    key = key.strip()
    if key and not gemini_tts.check_key(key):
        raise RuntimeError("Google ไม่รับคีย์นี้ ลองคัดลอกใหม่จาก aistudio.google.com")
    os.environ.pop(gemini_tts.VAR, None)
    if key:
        os.environ[gemini_tts.VAR] = key
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
            if key:
                winreg.SetValueEx(k, gemini_tts.VAR, 0, winreg.REG_SZ, key)
            else:
                try:
                    winreg.DeleteValue(k, gemini_tts.VAR)
                except FileNotFoundError:
                    pass
    return gemini_state()


def settings_state():
    profile = load_profile()
    el = profile["tts"].get("elevenlabs", {})
    gm = profile["tts"].get("gemini", {})
    return {"claude": claude_status(), "eleven": eleven_state(), "gemini": gemini_state(),
            "channels": channel_defaults(profile),
            "preview": {"provider": profile["tts"].get("preview", "edge"), "voice": gm.get("voice"), "model": gm.get("model")},
            "voice": {"name": el.get("voice_name"), "model": el.get("model"),
                      "preview": profile["tts"].get("edge", {}).get("voice")},
            "output_dir": profile["output_dir"], "duration_sec": profile["duration_sec"],
            "claude_model": profile.get("claude_model") or ""}


CLAUDE_MODELS = ("", "opus", "sonnet", "haiku")


def save_claude_model(model):
    """The Claude model Studio's chats run on ("" is the account's default)."""
    if model not in CLAUDE_MODELS:
        raise RuntimeError("ไม่รู้จักรุ่นนี้")
    p = SKILL / "profile.json"
    profile = json.loads(p.read_text(encoding="utf-8"))
    if model:
        profile["claude_model"] = model
    else:
        profile.pop("claude_model", None)
    write_json(p, profile)
    return {"claude_model": model}
