import json
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts")
sys.path.insert(0, SCRIPTS)
import history


class Repo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.repo = tmp.name
        before = os.getcwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, before)
        self.git("init", "-q", "-b", "main")
        self.base = self.commit("a.txt", "base")
        self.git("switch", "-qc", "pr")
        self.first = self.commit("a.txt", "first")

    def git(self, *args):
        who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
        return subprocess.run(["git", *who, *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name, text, *extra):
        with open(name, "w", encoding="utf-8") as f:
            f.write(text)
        self.git("add", ".")
        self.git("commit", "-qm", text, *extra)
        return self.git("rev-parse", "HEAD")


class Plan(Repo):
    def check(self, since, head, mode, kept):
        got = history.plan(since, head)
        self.assertEqual((got["mode"], got["since"]), (mode, kept))

    def test_no_new_commit_is_nothing(self):
        self.check(self.first, self.first, "nothing", self.first)

    def test_new_commits_are_incremental(self):
        head = self.commit("a.txt", "second")
        self.check(self.first, head, "incremental", self.first)

    def test_rewritten_history_is_full(self):
        head = self.commit("a.txt", "amended", "--amend")
        self.check(self.first, head, "full", None)

    def test_an_old_commit_that_is_gone_is_full(self):
        self.check("1" * 40, self.first, "full", None)

    def test_unknown_new_head_is_an_error_not_a_rewrite(self):
        with self.assertRaises(ValueError):
            history.plan(self.first, "2" * 40)


class Files(Repo):
    def test_merging_main_does_not_add_its_files(self):
        self.git("switch", "-q", "main")
        main = self.commit("other.txt", "someone else's work")
        self.git("switch", "-q", "pr")
        self.git("merge", "-q", "--no-edit", "main")
        head = self.commit("ödeme.txt", "ours")
        self.assertEqual(history.files_to_read(self.first, main, head), ["ödeme.txt"])

    def test_a_file_the_pr_took_back_is_left_out_even_when_main_changed_it(self):
        self.commit("a.txt", "second")
        self.git("switch", "-q", "main")
        main = self.commit("a.txt", "main moved on")
        self.git("switch", "-q", "pr")
        head = self.commit("a.txt", "base")
        self.assertEqual(history.files_to_read(self.first, main, head), [])

    def test_leaves_out_pr_files_that_did_not_change_since(self):
        head = self.commit("b.txt", "second")
        self.assertEqual(history.files_to_read(self.first, self.base, head), ["b.txt"])


class Cli(Repo):
    def cli(self, *args):
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, "history.py"), *args],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8")

    def test_plan_prints_the_mode(self):
        head = self.commit("a.txt", "second")
        self.assertEqual(json.loads(self.cli("plan", self.first, head).stdout)["mode"], "incremental")

    def test_only_a_commit_id_reaches_git(self):
        for bad in ("--output=written.txt", "--output=abcdef1", "abcdef1..main", "main", "HEAD", ""):
            for args in (("files", bad, self.base, self.first), ("files", self.first, bad, self.first),
                         ("files", self.first, self.base, bad), ("plan", bad, self.first),
                         ("plan", self.first, bad)):
                with self.subTest(args):
                    self.assertEqual(self.cli(*args).returncode, 2)

    def test_files_with_an_unknown_commit_is_an_error_not_an_empty_list(self):
        got = self.cli("files", "1" * 40, self.base, self.first)
        self.assertEqual((got.returncode, got.stdout), (2, ""))

    def test_a_wrong_command_is_an_error(self):
        for args in ((), ("bogus",), ("plan", self.first), ("files", self.first, self.base)):
            with self.subTest(args):
                got = self.cli(*args)
                self.assertEqual((got.returncode, got.stdout), (2, ""))

    def test_files_prints_names_as_they_are(self):
        head = self.commit("ödeme.txt", "second")
        self.assertEqual(json.loads(self.cli("files", self.first, self.base, head).stdout), ["ödeme.txt"])


if __name__ == "__main__":
    unittest.main()
