"""The server stops once no Studio window is open, but never while a job runs (lifetime.py)."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HERE.parent / "engine"), str(HERE)]

import lifetime  # noqa: E402
from jobs import Job, JOBS  # noqa: E402


class LifetimeTest(unittest.TestCase):
    def setUp(self):
        lifetime.PAGES.clear()
        lifetime._seen[0] = False
        lifetime._empty_since[0] = 1000.0
        JOBS.clear()

    def test_waits_for_the_first_page(self):
        self.assertFalse(lifetime.should_stop(1000 + lifetime.GRACE + 1))
        self.assertTrue(lifetime.should_stop(1000 + lifetime.FIRST_PAGE + 1))

    def test_stops_after_the_last_window_closes(self):
        lifetime.alive("a")
        lifetime.alive("b")
        lifetime.bye("a")
        t = lifetime._empty_since[0]
        self.assertFalse(lifetime.should_stop(t + 60))  # b still open
        lifetime.bye("b")
        t = lifetime._empty_since[0]
        self.assertFalse(lifetime.should_stop(t + 2))   # a reload says hello within the grace
        self.assertTrue(lifetime.should_stop(t + lifetime.GRACE + 1))

    def test_reload_keeps_it_running(self):
        lifetime.alive("a")
        lifetime.bye("a")
        lifetime.alive("b")
        self.assertFalse(lifetime.should_stop(lifetime._empty_since[0] + 60))

    def test_a_page_that_stopped_calling_counts_as_closed(self):
        lifetime.alive("a")
        t = lifetime.PAGES["a"]
        self.assertFalse(lifetime.should_stop(t + lifetime.STALE - 1))
        self.assertFalse(lifetime.should_stop(t + lifetime.STALE + 1))  # dropped now, grace starts
        self.assertTrue(lifetime.should_stop(t + lifetime.STALE + lifetime.GRACE + 2))

    def test_never_while_a_job_runs(self):
        lifetime.alive("a")
        lifetime.bye("a")
        job = Job("render", "x")
        t = lifetime._empty_since[0] + 600
        self.assertFalse(lifetime.should_stop(t))
        job.done = True
        self.assertFalse(lifetime.should_stop(t + 1))   # grace counts from the job's end
        self.assertTrue(lifetime.should_stop(t + lifetime.GRACE + 1))


if __name__ == "__main__":
    unittest.main()
