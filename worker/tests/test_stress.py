import unittest

from jdg.stress import Sample, StressGate, Thresholds

T = Thresholds(hold_seconds=60)
IDLE = Sample(load_per_core=0.2, cpu_temp_c=50.0, playback_sessions=0)


class StressGateTests(unittest.TestCase):
    def test_starts_running(self):
        self.assertFalse(StressGate(T).update(IDLE, now=0))

    def test_pauses_immediately_on_high_load(self):
        gate = StressGate(T)
        hot = Sample(1.3, 50.0, 0)
        self.assertTrue(gate.update(hot, now=0))

    def test_pauses_on_high_temperature(self):
        gate = StressGate(T)
        self.assertTrue(gate.update(Sample(0.1, 90.0, 0), now=0))

    def test_pauses_while_jellyfin_is_playing(self):
        gate = StressGate(T)
        self.assertTrue(gate.update(Sample(0.1, 50.0, 1), now=0))

    def test_playback_ignored_when_disabled(self):
        gate = StressGate(Thresholds(pause_on_playback=False))
        self.assertFalse(gate.update(Sample(0.1, 50.0, 3), now=0))

    def test_resumes_only_after_calm_hold(self):
        gate = StressGate(T)
        gate.update(Sample(1.5, 50.0, 0), now=0)
        self.assertTrue(gate.update(IDLE, now=10))    # calm starts
        self.assertTrue(gate.update(IDLE, now=60))    # only 50s calm
        self.assertFalse(gate.update(IDLE, now=71))   # 61s calm -> resume

    def test_calm_timer_resets_if_load_returns_between_low_and_high(self):
        gate = StressGate(T)
        gate.update(Sample(1.5, 50.0, 0), now=0)
        gate.update(IDLE, now=10)
        # 0.8 is above load_low (0.7) so it is not calm, but below high (1.0)
        gate.update(Sample(0.8, 50.0, 0), now=40)
        self.assertTrue(gate.update(IDLE, now=45))    # timer restarts here
        self.assertTrue(gate.update(IDLE, now=100))   # only 55s since restart
        self.assertFalse(gate.update(IDLE, now=106))

    def test_running_gate_does_not_pause_between_thresholds(self):
        gate = StressGate(T)
        self.assertFalse(gate.update(Sample(0.9, 80.0, 0), now=0))

    def test_missing_temperature_sensor_is_ignored(self):
        gate = StressGate(T)
        self.assertFalse(gate.update(Sample(0.2, None, 0), now=0))


class LoadReadingTests(unittest.TestCase):
    def test_uses_five_minute_load_average(self):
        from unittest import mock
        from jdg import stress

        with mock.patch("jdg.stress.os.getloadavg", return_value=(0.1, 2.0, 9.0)), \
             mock.patch("jdg.stress.os.cpu_count", return_value=4):
            self.assertAlmostEqual(stress.read_load_per_core(), 0.5)


if __name__ == "__main__":
    unittest.main()
