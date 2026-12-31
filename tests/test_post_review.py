import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts")
sys.path.insert(0, SCRIPTS)
from post_review import payload, verdict

DIFF = """diff --git a/src/a.js b/src/a.js
--- a/src/a.js
+++ b/src/a.js
@@ -1,3 +1,3 @@
 one
-two
+++ two
 three
@@ -20,2 +20,3 @@ function f() {
 twenty
+new
 twenty-one
\\ No newline at end of file
diff --git a/gone.js b/gone.js
--- a/gone.js
+++ /dev/null
@@ -1 +0,0 @@
-bye
diff --git a/new file.js b/new file.js
--- /dev/null
+++ b/new file.js\t
@@ -0,0 +1 @@
+hi
diff --git a/end.js b/end.js
--- a/end.js
+++ b/end.js
@@ -1 +1,2 @@
-old
\\ No newline at end of file
+first
+second
diff --git a/trick.js b/trick.js
--- a/trick.js
+++ b/trick.js
@@ -1,2 +1,2 @@
-a
-b
+x
+++ evil.js
@@ -9 +9 @@
-c
+d
"""


def finding(severity="normal", path="src/a.js", line=2, **more):
    return dict({"id": "f", "path": path, "line": line, "title": "t", "severity": severity,
                 "comment_id": None, "body": "text"}, **more)


class Verdict(unittest.TestCase):
    def check(self, findings, skipped, own, event, would_be):
        got = verdict(findings, skipped, own)
        self.assertEqual((got["event"], got["would_be"]), (event, would_be))
        return got

    def test_critical_requests_changes(self):
        self.check([finding(), finding("critical")], [], False, "REQUEST_CHANGES", "REQUEST_CHANGES")

    def test_normal_comments(self):
        self.check([finding()], [], False, "COMMENT", "COMMENT")

    def test_nothing_approves(self):
        self.check([], [], False, "APPROVE", "APPROVE")

    def test_a_skipped_step_blocks_approval_and_is_named(self):
        self.assertIn("mutation", self.check([], ["mutation"], False, None, None)["why"])

    def test_a_skipped_step_does_not_hide_a_critical_finding(self):
        self.check([finding("critical")], ["mutation"], False, "REQUEST_CHANGES", "REQUEST_CHANGES")

    def test_old_open_critical_still_requests_changes(self):
        self.check([finding("critical", comment_id=5)], [], False, "REQUEST_CHANGES", "REQUEST_CHANGES")

    def test_changes_already_requested_are_not_requested_again_without_news(self):
        old = finding("critical", comment_id=5)
        got = verdict([old], [], False, changes_requested=True)
        self.assertEqual((got["event"], got["would_be"]), (None, "REQUEST_CHANGES"))
        self.assertEqual(verdict([old, finding()], [], False, changes_requested=True)["event"], "REQUEST_CHANGES")
        self.assertEqual(verdict([], [], False, changes_requested=True)["event"], "APPROVE")

    def test_old_open_normal_finding_is_neither_repeated_nor_approved(self):
        self.check([finding(comment_id=5)], [], False, None, None)

    def test_own_pr_only_comments(self):
        self.check([finding("critical")], [], True, "COMMENT", "REQUEST_CHANGES")
        self.check([], [], True, None, "APPROVE")

    def test_own_pr_does_not_repeat_an_old_critical_finding(self):
        self.check([finding("critical", comment_id=5)], [], True, None, "REQUEST_CHANGES")


class Payload(unittest.TestCase):
    def test_approval_has_no_text(self):
        self.assertEqual(payload([], DIFF, "APPROVE", "abc", "ignored"), {"commit_id": "abc", "event": "APPROVE"})

    def test_lines_of_the_diff_go_inline(self):
        for path, line in (("src/a.js", 1), ("src/a.js", 2), ("src/a.js", 3), ("src/a.js", 21), ("src/a.js", 22), ("new file.js", 1), ("end.js", 1), ("end.js", 2), ("trick.js", 9)):
            with self.subTest((path, line)):
                got = payload([finding(path=path, line=line)], DIFF, "COMMENT", "abc", "sum")
                self.assertEqual(got["comments"], [{"path": path, "line": line, "side": "RIGHT", "body": "text"}])
                self.assertEqual(got["body"], "sum")

    def test_other_lines_go_to_the_text(self):
        for path, line in (("src/a.js", 4), ("src/a.js", 23), ("gone.js", 1), ("b.js", 1), ("end.js", 3), ("src/a.js", None)):
            with self.subTest((path, line)):
                got = payload([finding(path=path, line=line)], DIFF, "COMMENT", "abc", "sum")
                self.assertEqual(got["comments"], [])
                self.assertIn(f"`{path}:{line}`" if line else f"`{path}`", got["body"])
                self.assertIn("text", got["body"])

    def test_old_findings_are_not_posted_again(self):
        got = payload([finding(comment_id=5)], DIFF, "REQUEST_CHANGES", "abc", "sum")
        self.assertEqual((got["comments"], got["body"]), ([], "sum"))

    def test_text_is_required_unless_approving(self):
        found = [finding()]
        with self.assertRaises(ValueError):
            payload(found, DIFF, "COMMENT", "abc", " ")


FAKE_GH = '''
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
body = sys.stdin.buffer.read().decode("utf-8") if "--input" in args else ""
with open(os.path.join(here, "calls.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps({"args": args, "body": body}) + "\\n")
mode = os.environ.get("FAKE_MODE", "")
if "--input" in args:
    if mode == "post-fails":
        sys.exit("HTTP 422")
    print(json.dumps({"id": 900, "html_url": "https://github.com/o/r/pull/12#pullrequestreview-900"}))
else:
    if mode == "down":
        sys.exit("HTTP 503")
    print("moved" if mode == "moved" else "abc")
'''


class Send(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.write("fake_gh.py", FAKE_GH)
        self.write("gh.bat", f'@"{sys.executable}" "%~dp0fake_gh.py" %*\r\n')
        self.write("gh", f'#!/bin/sh\nexec "{sys.executable}" "$(dirname "$0")/fake_gh.py" "$@"\n')
        os.chmod(os.path.join(self.dir, "gh"), stat.S_IRWXU)
        self.write("pr.diff", DIFF)

    def write(self, name, text):
        with open(os.path.join(self.dir, name), "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def run_cli(self, *args, mode="", findings=None, **review):
        findings = [finding(body="ığüşöç"), finding(line=99, id="g")] if findings is None else findings
        data = {"owner": "o", "repo": "r", "number": 12, "head": "abc", "diff": os.path.join(self.dir, "pr.diff"),
                "summary": "özet", "skipped": [], "own_pr": False, "changes_requested": False, "sonar": None, "findings": findings}
        text = json.dumps(dict(data, **review), ensure_ascii=False)
        env = dict(os.environ, PATH=self.dir + os.pathsep + os.environ["PATH"], FAKE_MODE=mode)
        env.pop("PYTHONIOENCODING", None)
        env.pop("PYTHONUTF8", None)
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, "post_review.py"), *args],
                              input=text, capture_output=True, encoding="utf-8", env=env)

    def calls(self):
        path = os.path.join(self.dir, "calls.jsonl")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f]

    def posts(self):
        return [c for c in self.calls() if "--input" in c["args"]]

    def test_preview_shows_the_review_and_calls_nobody(self):
        got = self.run_cli("preview")
        self.assertEqual(got.returncode, 0, got.stderr)
        for text in ("COMMENT", "src/a.js:2", "ığüşöç", "özet"):
            self.assertIn(text, got.stdout)
        self.assertEqual(self.calls(), [])

    def test_a_failed_sonar_result_blocks_the_approval_and_is_named(self):
        for ran in (True, False):
            failed = {"ran": ran, "ok": False, "reasons": ["new_coverage is 66.7, the limit is 80"]}
            with self.subTest(ran):
                got = self.run_cli("preview", findings=[], sonar=failed)
                self.assertIn("nothing to send", got.stdout)
                self.assertIn("66.7", got.stdout)
        self.assertIn("APPROVE", self.run_cli("preview", findings=[], sonar={"ran": True, "ok": True, "reasons": []}).stdout)

    def test_the_preview_names_sonar_issues_that_have_no_comment(self):
        issues = [{"path": "src/a.js", "line": 2, "rule": "js:S1", "message": "covered one"},
                  {"path": "src/a.js", "line": 1, "rule": "js:S1", "message": "forgotten one"},
                  {"path": "src/a.js", "line": 2, "rule": "js:S2", "message": "same line, other problem"},
                  {"path": "src/a.js", "line": 1, "rule": "js:S3", "message": "covered by the second"},
                  {"path": "src/a.js", "line": 1, "rule": "js:S4", "message": "covered by its second rule"},
                  {"path": "trick.js", "line": 9, "rule": "js:S9", "message": "same rule, other file"},
                  {"path": "src/a.js", "line": 99, "rule": "js:S1", "message": "outside the diff"},
                  {"path": "src/other.js", "line": 1, "rule": "js:S1", "message": "untouched file"},
                  {"path": "src/a.js", "line": None, "rule": "js:S1", "message": "whole file"}]
        sonar = {"ran": True, "ok": True, "reasons": [], "issues": issues}
        for old in (None, 5):
            got = self.run_cli("preview", findings=[
                finding(rules=["js:S1"], comment_id=old), finding(line=1, rules=["js:S3", "js:S4"]),
                finding(line=9, rules=["js:S9"])], sonar=sonar).stdout
            self.assertIn("Sonar issues without a comment:\n  src/a.js:1 forgotten one\n"
                          "  src/a.js:2 same line, other problem\n"
                          "  trick.js:9 same rule, other file\n", got)
            for text in ("covered one", "covered by", "outside the diff", "untouched file", "whole file"):
                self.assertNotIn(text, got)
        self.assertNotIn("Sonar issues", self.run_cli(
            "preview", findings=[finding(rules=["js:S1"])], sonar=dict(sonar, issues=issues[:1])).stdout)

    def test_changes_already_requested_reach_the_verdict(self):
        got = self.run_cli("preview", findings=[finding("critical", comment_id=5)], changes_requested=True)
        self.assertIn("nothing to send", got.stdout)

    def test_a_review_that_forgets_sonar_is_refused(self):
        got = subprocess.run([sys.executable, os.path.join(SCRIPTS, "post_review.py"), "preview"], input=json.dumps(
            {"findings": [], "skipped": [], "own_pr": False, "changes_requested": False}), capture_output=True, encoding="utf-8")
        self.assertEqual((got.returncode, got.stdout), (2, ""))
        self.assertIn("sonar", got.stderr)

    def test_without_confirmation_nothing_is_sent(self):
        self.assertEqual(self.run_cli("send").returncode, 2)
        self.assertEqual(self.calls(), [])

    def test_sends_one_review_and_prints_its_link(self):
        got = self.run_cli("send", "--confirmed")
        self.assertEqual(got.returncode, 0, got.stderr)
        [post] = self.posts()
        self.assertIn("repos/o/r/pulls/12/reviews", post["args"])
        sent = json.loads(post["body"])
        self.assertEqual((sent["event"], sent["commit_id"]), ("COMMENT", "abc"))
        self.assertEqual(sent["comments"][0]["body"], "ığüşöç")
        self.assertEqual(got.stdout.strip(), "https://github.com/o/r/pull/12#pullrequestreview-900")

    def test_a_moved_head_sends_nothing(self):
        self.assertEqual(self.run_cli("send", "--confirmed", mode="moved").returncode, 3)
        self.assertEqual(self.posts(), [])

    def test_a_github_that_does_not_answer_is_not_a_moved_head(self):
        got = self.run_cli("send", "--confirmed", mode="down")
        self.assertEqual(got.returncode, 4)
        self.assertIn("503", got.stderr)
        self.assertEqual(self.posts(), [])

    def test_a_refused_review_is_an_error_without_a_result(self):
        got = self.run_cli("send", "--confirmed", mode="post-fails")
        self.assertEqual((got.returncode, got.stdout), (4, ""))
        self.assertIn("422", got.stderr)

    def test_a_wrong_severity_never_softens_the_verdict(self):
        for bad in ("Critical", "high", None):
            for command in (["preview"], ["send", "--confirmed"]):
                with self.subTest((bad, command)):
                    got = self.run_cli(*command, findings=[finding(bad, comment_id=5)])
                    self.assertEqual((got.returncode, got.stdout), (2, ""))
        self.assertEqual(self.posts(), [])

    def test_a_diff_that_cannot_be_read_is_an_error(self):
        for text in ("", DIFF.replace("diff --git", "\x1b[1mdiff --git"), "d\0i\0f\0f\0"):
            self.write("pr.diff", text)
            with self.subTest(text[:12]):
                self.assertEqual(self.run_cli("preview").returncode, 2)

    def test_no_verdict_means_nothing_to_send(self):
        got = self.run_cli("send", "--confirmed", findings=[], skipped=["e2e"])
        self.assertEqual(got.returncode, 2)
        self.assertEqual(self.posts(), [])


if __name__ == "__main__":
    unittest.main()
