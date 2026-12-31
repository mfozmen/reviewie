import json
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts")
sys.path.insert(0, SCRIPTS)
import state

OPEN = {"id": "f1", "path": "a.txt", "line": 1, "title": "t", "severity": "critical", "status": "open", "comment_id": 7}
DONE = dict(OPEN, id="f2", status="resolved")


class Repo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.home = os.path.join(tmp.name, "home")
        self.repo = os.path.join(tmp.name, "repo")
        os.makedirs(self.repo)
        self.git("init", "-q", "-b", "main")
        self.base = self.commit("a.txt", "base")
        self.git("switch", "-qc", "pr")
        self.first = self.commit("a.txt", "first")
        before = os.getcwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, before)
        self.state = {"head": self.first, "base": self.base, "findings": [OPEN, DONE], "skipped": []}

    def git(self, *args):
        who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
        return subprocess.run(["git", *who, *args], cwd=self.repo, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name, text, *extra):
        with open(os.path.join(self.repo, name), "w", encoding="utf-8") as f:
            f.write(text)
        self.git("add", ".")
        self.git("commit", "-qm", text, *extra)
        return self.git("rev-parse", "HEAD")


class Plan(Repo):
    def test_no_state_is_full(self):
        got = state.plan(None, self.first)
        self.assertEqual((got["mode"], got["since"], got["open"]), ("full", None, []))

    def test_same_head_is_nothing(self):
        self.assertEqual(state.plan(self.state, self.first)["mode"], "nothing")

    def test_new_commit_is_incremental(self):
        got = state.plan(self.state, self.commit("a.txt", "second"))
        self.assertEqual((got["mode"], got["since"], got["open"]), ("incremental", self.first, [OPEN]))

    def test_rewritten_history_is_full_and_keeps_open_findings(self):
        head = self.commit("a.txt", "amended", "--amend")
        got = state.plan(self.state, head)
        self.assertEqual((got["mode"], got["since"], got["open"]), ("full", None, [OPEN]))

    def test_a_step_skipped_last_time_is_not_forgotten(self):
        skipped = dict(self.state, skipped=["mutation"])
        for head in (self.first, self.commit("a.txt", "second")):
            got = state.plan(skipped, head)
            with self.subTest(head):
                self.assertEqual((got["mode"], got["since"], got["open"]), ("full", None, [OPEN]))
                self.assertIn("mutation", got["reason"])

    def test_unknown_old_commit_is_full(self):
        got = state.plan(dict(self.state, head="1" * 40), self.first)
        self.assertEqual((got["mode"], got["open"]), ("full", [OPEN]))

    def test_unknown_new_head_is_an_error_not_a_rewrite(self):
        with self.assertRaises(ValueError):
            state.plan(self.state, "2" * 40)


class Files(Repo):
    def test_merging_main_does_not_add_its_files(self):
        self.git("switch", "-q", "main")
        main = self.commit("other.txt", "someone else's work")
        self.git("switch", "-q", "pr")
        self.git("merge", "-q", "--no-edit", "main")
        head = self.commit("ödeme.txt", "ours")
        self.assertEqual(state.files_to_read(self.first, main, head), ["ödeme.txt"])

    def test_a_file_the_pr_took_back_is_left_out_even_when_main_changed_it(self):
        self.commit("a.txt", "second")
        self.git("switch", "-q", "main")
        main = self.commit("a.txt", "main moved on")
        self.git("switch", "-q", "pr")
        head = self.commit("a.txt", "base")
        self.assertEqual(state.files_to_read(self.first, main, head), [])

    def test_leaves_out_pr_files_that_did_not_change_since(self):
        head = self.commit("b.txt", "second")
        self.assertEqual(state.files_to_read(self.first, self.base, head), ["b.txt"])


class Save(Repo):
    def cli(self, *args, text=""):
        env = dict(os.environ, HOME=self.home, USERPROFILE=self.home)
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, "state.py"), *args],
                              cwd=self.repo, input=text, capture_output=True, text=True, encoding="utf-8", env=env)

    def review(self, findings, skipped=()):
        return json.dumps({"owner": "O", "repo": "r", "number": 12, "head": self.first,
                           "findings": findings, "skipped": list(skipped)}, ensure_ascii=False)

    def test_saved_state_drives_the_next_plan(self):
        saved = self.cli("save", self.base, text=self.review([OPEN, DONE]))
        self.assertEqual(saved.returncode, 0, saved.stderr)
        head = self.commit("a.txt", "second")
        got = json.loads(self.cli("plan", "o/R/12", head).stdout)
        self.assertEqual((got["mode"], got["since"], got["open"]), ("incremental", self.first, [OPEN]))

    def test_saved_skipped_steps_make_the_next_review_full(self):
        self.cli("save", self.base, text=self.review([OPEN], ["mutation"]))
        got = json.loads(self.cli("plan", "o/r/12", self.first).stdout)
        self.assertEqual(got["mode"], "full")

    def test_a_scan_that_did_not_run_makes_the_next_review_full(self):
        for sonar, mode in (({"ran": False, "ok": False, "reasons": ["x"]}, "full"),
                            ({"ran": True, "ok": False, "reasons": ["x"]}, "nothing"), (None, "nothing")):
            with self.subTest(sonar):
                review = dict(json.loads(self.review([])), sonar=sonar)
                self.assertEqual(self.cli("save", self.base, text=json.dumps(review)).returncode, 0)
                self.assertEqual(json.loads(self.cli("plan", "o/r/12", self.first).stdout)["mode"], mode)

    def test_names_that_differ_only_in_the_split_do_not_share_state(self):
        self.assertNotEqual(state.path_for("a-b/c/1"), state.path_for("a/b-c/1"))
        self.assertNotEqual(state.path_for("a_b/c/1"), state.path_for("a/b_c/1"))

    def test_the_case_of_a_name_does_not_matter(self):
        self.assertEqual(str(state.path_for("Own/Repo/1")), str(state.path_for("own/repo/1")))

    def test_a_key_cannot_leave_the_state_folder(self):
        for bad in ("../x/1", "a/../1", "a/b/../1", "a/b", "a/b/x"):
            with self.subTest(bad), self.assertRaises(ValueError):
                state.path_for(bad)

    def test_a_finding_with_an_unknown_status_or_severity_is_refused(self):
        for bad in (dict(OPEN, status="fixed"), dict(OPEN, severity="high"), {"id": "x"}):
            with self.subTest(bad):
                got = self.cli("save", self.base, text=self.review([bad]))
                self.assertEqual(got.returncode, 2)
                self.assertFalse(os.path.exists(os.path.join(self.home, ".claude", "reviewie", "state", "o", "r", "12.json")))

    def test_only_a_commit_id_reaches_git(self):
        target = os.path.join(self.repo, "written.txt")
        for bad in ("--output=written.txt", "main", "HEAD", ""):
            for args in (("files", bad, self.base, self.first), ("files", self.first, bad, self.first),
                         ("files", self.first, self.base, bad), ("plan", "o/r/12", bad)):
                with self.subTest(args):
                    self.assertEqual(self.cli(*args).returncode, 2)
            with self.subTest(base=bad):
                self.assertEqual(self.cli("save", bad, text=self.review([])).returncode, 2)
        self.assertFalse(os.path.exists(target))

    def test_files_are_read_from_the_current_folder(self):
        head = self.commit("ödeme.txt", "second")
        self.assertEqual(json.loads(self.cli("files", self.first, self.base, head).stdout), ["ödeme.txt"])

    def test_broken_state_file_is_an_error(self):
        folder = os.path.join(self.home, ".claude", "reviewie", "state", "o", "r")
        os.makedirs(folder)
        path = os.path.join(folder, "12.json")
        good = {"head": self.first, "base": self.base, "skipped": [], "findings": []}
        for broken in ("{half", "[]", '{"head": 1}', json.dumps(dict(good, skipped=None)),
                       json.dumps(dict(good, findings=[dict(OPEN, status="fixed")]))):
            with open(path, "w") as f:
                f.write(broken)
            got = self.cli("plan", "o/r/12", self.first)
            with self.subTest(broken), open(path) as f:
                self.assertEqual(got.returncode, 2)
                self.assertEqual(len(got.stderr.strip().splitlines()), 1)
                self.assertEqual(f.read(), broken)


if __name__ == "__main__":
    unittest.main()
