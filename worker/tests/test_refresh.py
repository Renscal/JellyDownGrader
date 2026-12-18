import unittest

from jdg.refresh import RefreshPolicy


class RefreshPolicyTests(unittest.TestCase):
    def test_every_movie_refreshes_immediately(self):
        p = RefreshPolicy()
        self.assertTrue(p.on_movie_done())
        self.assertTrue(p.on_movie_done())

    def test_episode_does_not_refresh_mid_season(self):
        p = RefreshPolicy()
        self.assertFalse(p.on_episode_done("s1e1", season_complete=False))
        self.assertFalse(p.on_episode_done("s1e2", season_complete=False))

    def test_refresh_when_season_completes(self):
        p = RefreshPolicy()
        p.on_episode_done("s1e1", season_complete=False)
        p.on_episode_done("s1e2", season_complete=False)
        self.assertTrue(p.on_episode_done("s1e3", season_complete=True))
        self.assertEqual(p.pending_episodes, set())

    def test_user_pause_flushes_pending_episodes(self):
        p = RefreshPolicy()
        p.on_episode_done("s1e1", season_complete=False)
        self.assertTrue(p.on_user_pause())
        self.assertEqual(p.pending_episodes, set())

    def test_user_pause_with_nothing_pending_does_not_refresh(self):
        p = RefreshPolicy()
        self.assertFalse(p.on_user_pause())

    def test_movie_refresh_clears_pending_episodes(self):
        p = RefreshPolicy()
        p.on_episode_done("s1e1", season_complete=False)
        self.assertTrue(p.on_movie_done())
        self.assertFalse(p.on_user_pause())


if __name__ == "__main__":
    unittest.main()
