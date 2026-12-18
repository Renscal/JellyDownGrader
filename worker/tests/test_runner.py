import sys
import time
import unittest

from jdg.runner import CommandFailed, run_pausable


class RunnerTests(unittest.TestCase):
    def test_returns_exit_code_and_stderr(self):
        r = run_pausable([sys.executable, "-c", "import sys; sys.stderr.write('oops'); sys.exit(3)"],
                         should_pause=lambda: False, poll_seconds=0.05)
        self.assertEqual(r.returncode, 3)
        self.assertEqual(r.stderr, "oops")

    def test_pause_then_resume_keeps_process_alive_and_finishes(self):
        start = time.monotonic()
        flag = {"pause": False}

        def should_pause():
            elapsed = time.monotonic() - start
            flag["pause"] = 0.3 < elapsed < 1.3
            return flag["pause"]

        r = run_pausable([sys.executable, "-c", "import time; time.sleep(1.5)"],
                         should_pause=should_pause, poll_seconds=0.05)
        self.assertEqual(r.returncode, 0)
        self.assertGreater(r.paused_seconds, 0.5)

    def test_timeout_kills_the_process(self):
        with self.assertRaises(CommandFailed):
            run_pausable([sys.executable, "-c", "import time; time.sleep(30)"],
                         should_pause=lambda: False, poll_seconds=0.05, timeout=0.5)


if __name__ == "__main__":
    unittest.main()
