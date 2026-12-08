"""Stop the server when the Studio window is closed (server.py --close-with-window).

Each open Studio page says it is alive every 20 s and says goodbye when it closes. When no page
is left, the server waits a few seconds (a reload says hello again at once) and stops, but never
while a job (export, voice, post, chat, viral batch) is still running: it stops after the last one
ends. A page that stopped calling without a goodbye (a crash) counts as closed after STALE seconds;
Chrome slows the timers of a minimised window to one a minute, so STALE is well above that.
"""
import subprocess
import sys
import threading
import time

from jobs import JOBS

GRACE = 8          # seconds with no page open before stopping (covers a reload)
STALE = 180        # seconds without a call before a page counts as closed
FIRST_PAGE = 120   # seconds to wait for the first page after start

PAGES = {}         # page id -> last call (time.time())
_lock = threading.Lock()
_empty_since = [time.time()]
_seen = [False]    # a page has called at least once


def alive(pid):
    if pid:
        with _lock:
            if pid[:40] not in PAGES:
                print(time.strftime("%H:%M:%S"), f"window open ({len(PAGES) + 1})")
            PAGES[pid[:40]] = time.time()
            _seen[0] = True


def bye(pid):
    with _lock:
        if PAGES.pop((pid or "")[:40], None):
            print(time.strftime("%H:%M:%S"), f"window closed ({len(PAGES)} left)")
        if not PAGES:
            _empty_since[0] = time.time()


def working():
    return any(not j.done for j in JOBS.values())


def should_stop(now):
    with _lock:
        for pid, t in list(PAGES.items()):
            if now - t > STALE:
                del PAGES[pid]
                if not PAGES:
                    _empty_since[0] = now
        if PAGES:
            return False
        idle = now - _empty_since[0]
    if working():
        _empty_since[0] = now   # count the grace from the end of the last job
        return False
    return idle >= (GRACE if _seen[0] else FIRST_PAGE)


def watch(server):
    """Run in a thread: shut the server down once no Studio page is open and nothing is running."""
    def loop():
        while True:
            time.sleep(2)
            if should_stop(time.time()):
                print("no Studio window open: stopping")
                server.shutdown()
                return
    threading.Thread(target=loop, daemon=True).start()


def hide_child_consoles():
    """Under pythonw the server has no console, so every ffmpeg, ffprobe or python it starts
    would open (and flash) a console window of its own. Start them all with CREATE_NO_WINDOW
    unless the caller asked for a window (the Claude login uses CREATE_NEW_CONSOLE)."""
    if sys.platform != "win32":
        return
    import ctypes
    if ctypes.windll.kernel32.GetConsoleWindow():
        return  # started from a console: children share it, nothing flashes
    from pathlib import Path
    console_py = Path(sys.executable).with_name("python.exe")
    if Path(sys.executable).name.lower() == "pythonw.exe" and console_py.is_file():
        sys.executable = str(console_py)  # Python children run hidden but with a console to share
    shown = subprocess.CREATE_NEW_CONSOLE | subprocess.DETACHED_PROCESS
    init = subprocess.Popen.__init__

    def hidden_init(self, *a, **k):
        flags = k.get("creationflags", 0) or 0
        if not flags & shown:
            k["creationflags"] = flags | subprocess.CREATE_NO_WINDOW
        init(self, *a, **k)
    subprocess.Popen.__init__ = hidden_init
