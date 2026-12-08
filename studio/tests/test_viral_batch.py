"""The viral batch makes clips one after another, keeps going past one failure, stops after two."""
import time

import viral_batch
from jobs import Job


def fake_chat(results, texts):
    it = iter(results)

    def start(slug, text, topic=None, resume=None, finish=True):
        assert finish is False
        texts.append(text)
        j = Job("chat", None)
        r = next(it)
        j.result = {"project": r} if r else None
        if not r:
            j.add("error", "boom")
        j.done = True
        return j
    return start


def run(monkeypatch, results, count):
    texts = []
    monkeypatch.setattr(viral_batch, "start_chat", fake_chat(results, texts))
    monkeypatch.setattr(viral_batch, "finish_clip", lambda slug: ["ปก"])
    job = viral_batch.start_viral_batch(count, "แมว")
    for _ in range(100):
        if job.done:
            break
        time.sleep(0.05)
    return job, texts


def test_makes_each_clip(monkeypatch):
    job, texts = run(monkeypatch, ["a", None, "b"], 3)
    assert job.done and job.ok
    assert job.result["made"] == ["a", "b"]
    assert all("เลือกเรื่องไวรัลเอง ในหมวด แมว" in t and "[สไตล์ ไวรัล]" in t for t in texts)


def test_stops_after_two_failures(monkeypatch):
    job, texts = run(monkeypatch, [None, None, "c"], 3)
    assert job.done and not job.ok and len(texts) == 2
