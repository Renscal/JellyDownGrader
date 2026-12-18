import unittest
from datetime import datetime, timedelta

from jdg.ordering import Episode, Library, Movie, Series, build_queue

NOW = datetime(2026, 12, 18, 12, 0)


def days_ago(n: float) -> datetime:
    return NOW - timedelta(days=n)


class OrderingTests(unittest.TestCase):
    def test_movies_come_first_newest_added_first(self):
        lib = Library(movies=[
            Movie("old", days_ago(30)),
            Movie("new", days_ago(1)),
        ])
        self.assertEqual(build_queue(lib, NOW), ["new", "old"])

    def test_done_items_are_skipped(self):
        lib = Library(movies=[Movie("a", days_ago(1), done=True), Movie("b", days_ago(2))])
        self.assertEqual(build_queue(lib, NOW), ["b"])

    def test_movies_precede_series(self):
        lib = Library(
            movies=[Movie("m", days_ago(10))],
            series=[Series("s", days_ago(1))],
            episodes=[Episode("e1", "s", 1, 1)],
        )
        self.assertEqual(build_queue(lib, NOW), ["m", "e1"])

    def test_recent_series_ordered_newest_added_first(self):
        lib = Library(
            series=[
                Series("older", days_ago(3), plays_7d=999),
                Series("newest", days_ago(1), plays_7d=0),
            ],
            episodes=[
                Episode("o1", "older", 1, 1),
                Episode("n1", "newest", 1, 1),
            ],
        )
        self.assertEqual(build_queue(lib, NOW), ["n1", "o1"])

    def test_no_recent_series_falls_back_to_7_day_popularity(self):
        lib = Library(
            series=[
                Series("quiet", days_ago(40), plays_7d=2),
                Series("popular", days_ago(60), plays_7d=50),
            ],
            episodes=[
                Episode("q1", "quiet", 1, 1),
                Episode("p1", "popular", 1, 1),
            ],
        )
        self.assertEqual(build_queue(lib, NOW), ["p1", "q1"])

    def test_popularity_ties_break_by_newest_added(self):
        lib = Library(
            series=[
                Series("a", days_ago(40), plays_7d=5),
                Series("b", days_ago(50), plays_7d=5),
            ],
            episodes=[Episode("a1", "a", 1, 1), Episode("b1", "b", 1, 1)],
        )
        self.assertEqual(build_queue(lib, NOW), ["a1", "b1"])

    def test_one_series_completes_before_the_next_and_episodes_are_ordered(self):
        lib = Library(
            series=[Series("s", days_ago(1)), Series("t", days_ago(2))],
            episodes=[
                Episode("s2e1", "s", 2, 1),
                Episode("t1e1", "t", 1, 1),
                Episode("s1e2", "s", 1, 2),
                Episode("s1e1", "s", 1, 1),
                Episode("s1e10", "s", 1, 10),
            ],
        )
        self.assertEqual(
            build_queue(lib, NOW),
            ["s1e1", "s1e2", "s1e10", "s2e1", "t1e1"],
        )

    def test_done_episodes_are_skipped(self):
        lib = Library(
            series=[Series("s", days_ago(1))],
            episodes=[Episode("e1", "s", 1, 1, done=True), Episode("e2", "s", 1, 2)],
        )
        self.assertEqual(build_queue(lib, NOW), ["e2"])


if __name__ == "__main__":
    unittest.main()
