import copy
import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)
from sonar import judge


def fixture(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as f:
        data = json.load(f)
    return data["gate"], data["measures"]


def covered():
    """The real small-change answer, with every new line covered."""
    gate, measures = fixture("sonar-ignored.json")
    gate["projectStatus"]["conditions"][0]["actualValue"] = "100.0"
    measures["component"]["measures"][3]["period"]["value"] = "100.0"
    return gate, measures


class Judge(unittest.TestCase):
    def test_zero_new_lines_with_code_in_the_diff_did_not_run(self):
        got = judge(*fixture("sonar-empty.json"), [], 7)
        self.assertEqual((got["ran"], got["ok"]), (False, False))

    def test_docs_only_change_passes(self):
        got = judge(*fixture("sonar-empty.json"), [], 0)
        self.assertEqual((got["ran"], got["ok"]), (True, True))

    def test_ignored_condition_is_not_a_pass(self):
        got = judge(*fixture("sonar-ignored.json"), [], 7)
        self.assertEqual((got["ran"], got["ok"], got["new_coverage"]), (True, False, 66.7))
        self.assertIn("66.7", " ".join(got["reasons"]))

    def test_all_good_passes(self):
        got = judge(*covered(), [], 7)
        self.assertEqual((got["ran"], got["ok"], got["new_coverage"], got["reasons"]), (True, True, 100.0, []))

    def test_a_value_on_the_limit_passes_and_over_it_fails(self):
        gate, measures = covered()
        duplicates = gate["projectStatus"]["conditions"][1]
        duplicates["actualValue"] = "3"
        self.assertTrue(judge(gate, measures, [], 7)["ok"])
        duplicates["actualValue"] = "3.1"
        self.assertFalse(judge(gate, measures, [], 7)["ok"])

    def test_coverage_on_the_limit_passes(self):
        gate, measures = covered()
        gate["projectStatus"]["conditions"][0]["actualValue"] = "80"
        self.assertTrue(judge(gate, measures, [], 7)["ok"])

    def test_a_red_gate_fails_even_when_the_numbers_look_fine(self):
        gate, measures = covered()
        gate["projectStatus"]["status"] = "ERROR"
        self.assertFalse(judge(gate, measures, [], 7)["ok"])

    def test_missing_measure_did_not_run(self):
        for index in (1, 3):
            gate, measures = covered()
            gone = measures["component"]["measures"].pop(index)["metric"]
            with self.subTest(gone):
                got = judge(gate, measures, [], 7)
                self.assertEqual((got["ran"], got["ok"]), (False, False))

    def test_seeing_only_a_small_part_of_the_change_did_not_run(self):
        self.assertFalse(judge(*covered(), [], 500)["ran"])
        self.assertTrue(judge(*covered(), [], 14)["ran"])
        self.assertFalse(judge(*covered(), [], 15)["ran"])

    def test_no_gate_result_did_not_run(self):
        gate, measures = covered()
        gate["projectStatus"]["status"] = "NONE"
        self.assertFalse(judge(gate, measures, [], 7)["ran"])


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        gate, measures = covered()
        answers = {
            "/api/project_analyses/search": {"analyses": [{"projectVersion": "head1"}]},
            "/api/qualitygates/project_status": gate,
            "/api/measures/component": measures,
            "/api/issues/search": {"paging": {"total": 2}, "issues": [
                {"component": "reviewie:o:r:src/a.js", "line": int(query.get("p", ["1"])[0]), "message": "m", "rule": "js:S1", "severity": "MAJOR"}]},
            "/api/hotspots/search": {"paging": {"total": 1}, "hotspots": [
                {"component": "reviewie:o:r:src/b.js", "line": 9, "message": "h", "ruleKey": "js:S2"}]},
        }
        good = self.headers.get("Authorization") == "Bearer good-token"
        body = json.dumps(answers.get(url.path) if good else {"errors": []}).encode()
        self.send_response(200 if good else 401)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Read(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def run_cli(self, token, head="head1"):
        env = {k: v for k, v in os.environ.items() if k != "SONAR_TOKEN"}
        if token:
            env["SONAR_TOKEN"] = token
        return subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "sonar.py"), "--url", f"http://127.0.0.1:{self.server.server_port}/",
             "--project", "reviewie:o:r", "--head", head, "--code-lines", "7"], capture_output=True, text=True, env=env)

    def test_reads_every_page_of_issues_and_the_hotspots(self):
        got = self.run_cli("good-token")
        self.assertEqual(got.returncode, 0, got.stderr)
        result = json.loads(got.stdout)
        self.assertTrue(result["ok"])
        self.assertEqual([(i["path"], i["line"]) for i in result["issues"]], [("src/a.js", 1), ("src/a.js", 2), ("src/b.js", 9)])

    def test_the_result_of_another_commit_did_not_run(self):
        result = json.loads(self.run_cli("good-token", head="head2").stdout)
        self.assertEqual((result["ran"], result["ok"]), (False, False))

    def test_token_is_never_printed(self):
        got = self.run_cli("bad-token-123")
        self.assertEqual(got.returncode, 2)
        self.assertNotIn("bad-token-123", got.stdout + got.stderr)
        self.assertEqual(len(got.stderr.strip().splitlines()), 1)

    def test_no_token_is_an_error(self):
        self.assertEqual(self.run_cli(None).returncode, 2)


if __name__ == "__main__":
    unittest.main()
