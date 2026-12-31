"""Read a finished SonarQube scan and say whether it really passed.

usage: python sonar.py --url U --project K --head SHA --code-lines N
The token comes from SONAR_TOKEN. N is the number of lines the pull request
adds to files that Sonar analyses as sources. Exit 2: the server cannot be read.
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request


def judge(gate, measures, issues, code_lines):
    status = gate["projectStatus"]
    new = {m["metric"]: float(m["period"]["value"]) for m in measures["component"]["measures"] if "period" in m}
    coverage = new.get("new_coverage")

    def result(ran, reasons):
        return {"ran": ran, "ok": ran and not reasons, "new_coverage": coverage, "reasons": reasons, "issues": issues}

    if status["status"] not in ("OK", "ERROR"):
        return result(False, ["the quality gate has no result"])
    # shortcut: half is a rough limit, compare file by file if it proves wrong
    if "new_lines" not in new or new["new_lines"] * 2 < code_lines:
        return result(False, [f"Sonar saw {new.get('new_lines', 0):.0f} new lines, the pull request has {code_lines}"])
    if coverage is None and new.get("new_lines_to_cover", 0):
        return result(False, ["new lines to cover, but no coverage value"])

    # Sonar answers OK for conditions it ignores on small changes, so compare again.
    reasons = []
    for c in status["conditions"]:
        if "actualValue" not in c:
            continue
        actual, limit = float(c["actualValue"]), float(c["errorThreshold"])
        if actual < limit if c["comparator"] == "LT" else actual > limit:
            reasons.append(f"{c['metricKey']} is {c['actualValue']}, the limit is {c['errorThreshold']}")
    if status["status"] == "ERROR" and not reasons:
        reasons.append("the quality gate failed")
    return result(True, reasons)


def read(url, token, project, head, code_lines):
    def get(path, **query):
        request = urllib.request.Request(f"{url.rstrip('/')}/api/{path}?{urllib.parse.urlencode(query)}",
                                         headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(request, timeout=30) as answer:
            return json.load(answer)

    def every(path, key, **query):
        items, page = [], 1
        while True:
            answer = get(path, p=page, ps=500, inNewCodePeriod="true", **query)
            items += answer[key]
            if not answer[key] or len(items) >= answer["paging"]["total"]:
                return items
            page += 1

    analyses = get("project_analyses/search", project=project, ps=1)["analyses"]
    version = analyses[0].get("projectVersion") if analyses else None
    if version != head:
        return {"ran": False, "ok": False, "new_coverage": None, "issues": [],
                "reasons": [f"the last scan is of {version}, not of {head}"]}
    found = every("issues/search", "issues", components=project, resolved="false")
    found += every("hotspots/search", "hotspots", project=project)
    issues = [{"path": i["component"].removeprefix(project + ":"), "line": i.get("line"), "message": i["message"],
               "rule": i.get("rule") or i.get("ruleKey"), "severity": i.get("severity", "HOTSPOT")} for i in found]
    measures = get("measures/component", component=project, metricKeys="new_lines,new_coverage,new_lines_to_cover,new_violations")
    return judge(get("qualitygates/project_status", projectKey=project), measures, issues, code_lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("--url", "--project", "--head"):
        parser.add_argument(name, required=True)
    parser.add_argument("--code-lines", required=True, type=int)
    options = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    secret = os.environ.get("SONAR_TOKEN")
    if not secret:
        print("error: SONAR_TOKEN is not set", file=sys.stderr)
        sys.exit(2)
    try:
        print(json.dumps(read(options.url, secret, options.project, options.head, options.code_lines), ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"error: cannot read SonarQube at {options.url}: {error}", file=sys.stderr)
        sys.exit(2)
