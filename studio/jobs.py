"""Background jobs (exports, voice, posting, chats) and the lock that runs exports one at a time."""
import re
import subprocess
import sys
import threading
import time
import uuid

from core import ENGINE, FLAGS


# ---------------------------------------------------------------- background jobs

JOBS = {}


class Job:
    def __init__(self, kind, slug):
        self.id, self.kind, self.slug = uuid.uuid4().hex[:10], kind, slug
        self.log, self.done, self.ok, self.result = [], False, None, None
        self.proc, self.stopped, self.queued = None, False, False
        self.started = time.time()
        JOBS[self.id] = self

    def stop(self):
        """End the job's process and everything it started (Claude runs tools as child processes)."""
        self.stopped = True
        if self.proc and self.proc.poll() is None:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True,
                               creationflags=FLAGS)
            else:
                self.proc.kill()

    def add(self, kind, text):
        self.log.append({"kind": kind, "text": text})

    def view(self, since):
        return {"id": self.id, "kind": self.kind, "slug": self.slug, "queued": self.queued,
                "ahead": sum(1 for j in JOBS.values() if j.kind in EXPORTS and not j.done and j.started < self.started)
                if self.queued else 0,
                "done": self.done, "ok": self.ok,
                "result": self.result, "log": self.log[since:], "next": len(self.log)}


def busy(slug, kind):
    return next((j for j in JOBS.values() if j.slug == slug and j.kind == kind and not j.done), None)


EXPORT_LOCK = threading.Lock()
EXPORTS = ("render", "draft")


def start_process_job(kind, slug, cmd, cwd=ENGINE):
    job = Job(kind, slug)

    def work():
        if kind in EXPORTS:
            job.queued = True
            EXPORT_LOCK.acquire()
            job.queued = False
            if job.stopped:
                EXPORT_LOCK.release()
                job.add("error", "ยกเลิกแล้ว")
                job.ok, job.done = False, True
                return
        try:
            run_process(job, cmd, cwd)
        finally:
            if kind in EXPORTS:
                EXPORT_LOCK.release()

    threading.Thread(target=work, daemon=True).start()
    return job


def run_process(job, cmd, cwd):
    p = job.proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    creationflags=FLAGS)
    buf = b""
    while chunk := p.stdout.read1(4096):
        buf += chunk
        *parts, buf = re.split(rb"[\r\n]", buf)
        for part in parts:
            if part.strip():
                job.add("out", part.decode("utf-8", "replace"))
    if buf.strip():
        job.add("out", buf.decode("utf-8", "replace"))
    job.ok = p.wait() == 0 and not job.stopped
    if job.stopped:
        job.add("error", "หยุดแล้ว")
    job.done = True
