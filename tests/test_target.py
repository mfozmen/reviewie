import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
from target import parse

WANT = {"owner": "o", "repo": "r", "number": 12}


class Target(unittest.TestCase):
    def test_accepts_a_link_to_any_tab_of_the_pr(self):
        for link in (
            "https://github.com/o/r/pull/12",
            "https://github.com/o/r/pull/12/",
            "https://github.com/o/r/pull/12/files",
            "https://github.com/o/r/pull/12/commits/abc123",
            "https://github.com/o/r/pull/12#discussion_r99",
            "https://github.com/o/r/pull/12?w=1",
            "github.com/o/r/pull/12",
            " <https://github.com/o/r/pull/12> ",
        ):
            with self.subTest(link):
                self.assertEqual(parse(link, None), WANT)

    def test_a_number_means_the_current_repo(self):
        self.assertEqual(parse("12", "o/r"), WANT)
        self.assertEqual(parse("#12", "o/r"), WANT)

    def test_a_link_wins_over_the_current_repo(self):
        self.assertEqual(parse("https://github.com/o/r/pull/12", "x/y"), WANT)

    def test_a_number_without_a_repo_is_refused(self):
        with self.assertRaises(ValueError):
            parse("12", None)

    def test_refuses_anything_else(self):
        for bad in (
            "https://github.com/o/r/issues/12",
            "https://gitlab.com/o/r/pull/12",
            "https://github.com.evil.io/o/r/pull/12",
            "https://evil.io/github.com/o/r/pull/12",
            "https://github.com/o/r/pull/12abc",
            "https://github.com/../r/pull/12",
            "https://github.com/o/../pull/12",
            "abc",
            "",
        ):
            with self.subTest(bad), self.assertRaises(ValueError):
                parse(bad, "o/r")


if __name__ == "__main__":
    unittest.main()
