"""Decide the verdict, show the review, and send it once the user has said yes.

usage: python post_review.py preview <review.json>
       python post_review.py send <review.json> --confirmed

review.json: owner, repo, number, head, diff (path of `git diff base...head`),
summary (one sentence in the comment language), skipped, own_pr, findings.
A finding that already has a comment_id was posted before and is not repeated.
send writes the new comment ids into review.json and prints the link of the review.
Exit 2: bad input or nothing to send. 3: the head moved. 4: GitHub refused.
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from state import check


def is_open(finding):
    return finding["status"] == "open"


def is_new(finding):
    return is_open(finding) and not finding.get("comment_id")


def verdict(findings, skipped, own_pr):
    found = [f for f in findings if is_open(f)]
    new = any(is_new(f) for f in found)
    if any(f["severity"] == "critical" for f in found):
        event = would_be = "REQUEST_CHANGES"
        why = "a critical finding is open"
    elif new:
        event = would_be = "COMMENT"
        why = "findings, none critical"
    elif found:
        event = would_be = None
        why = "only findings that were posted before are open"
    elif skipped:
        event = would_be = None
        why = "no approval, these steps did not run: " + ", ".join(skipped)
    else:
        event = would_be = "APPROVE"
        why = "nothing important found"
    if own_pr and event:
        event = "COMMENT" if new else None
        why += "; GitHub allows only comments on your own pull request"
    return {"event": event, "would_be": would_be, "why": why}


def diff_lines(diff):
    """(path, line) of every line a comment can sit on, on the new side."""
    lines, path, line, old_left, new_left = set(), None, 0, 0, 0
    for text in diff.split("\n"):
        if old_left > 0 or new_left > 0:
            if text.startswith("\\"):
                continue
            if text.startswith("-"):
                old_left -= 1
                continue
            lines.add((path, line))
            line += 1
            new_left -= 1
            if not text.startswith("+"):
                old_left -= 1
        elif text.startswith("+++ "):
            path = text[4:].rstrip("\t\r").removeprefix("b/")
        elif hunk := re.match(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", text):
            old_left, line, new_left = int(hunk[1] or 1), int(hunk[2]), int(hunk[3] or 1)
    return lines


def payload(findings, diff, event, head, summary):
    if event == "APPROVE":
        return {"commit_id": head, "event": event}
    if not summary.strip():
        raise ValueError("GitHub needs a summary for this review")
    allowed, comments, body = diff_lines(diff), [], [summary]
    for f in filter(is_new, findings):
        if (f["path"], f["line"]) in allowed:
            comments.append({"path": f["path"], "line": f["line"], "side": "RIGHT", "body": f["body"]})
        else:
            place = f"{f['path']}:{f['line']}" if f["line"] else f["path"]
            body.append(f"`{place}`\n{f['body']}")
    return {"commit_id": head, "event": event, "body": "\n\n".join(body), "comments": comments}


def gh(*args, data=None):
    # On Windows a bare name does not find gh.bat or gh.cmd.
    program = shutil.which("gh")
    if not program:
        raise OSError("gh is not installed")
    return subprocess.run([program, "api", *args], input=data, capture_output=True, encoding="utf-8")


def show(decision, review):
    print(f"verdict: {decision['event'] or 'nothing to send'} ({decision['why']})")
    if decision["would_be"] != decision["event"]:
        print(f"on someone else's pull request: {decision['would_be']}")
    if review:
        print(f"\n{review.get('body') or '(no text)'}")
        for c in review.get("comments", []):
            print(f"\n--- {c['path']}:{c['line']}\n{c['body']}")


def send(path, data, review):
    pull = f"repos/{data['owner']}/{data['repo']}/pulls/{data['number']}"
    now = gh(pull, "--jq", ".head.sha")
    if now.returncode:
        print(f"error: {now.stderr.strip()}", file=sys.stderr)
        return 4
    if now.stdout.strip() != data["head"]:
        print(f"error: the head moved to {now.stdout.strip()}, nothing was sent; review the new commits first", file=sys.stderr)
        return 3
    posted = gh(f"{pull}/reviews", "--method", "POST", "--input", "-", data=json.dumps(review))
    if posted.returncode:
        print(f"error: GitHub refused the review: {posted.stderr.strip()} {posted.stdout.strip()}", file=sys.stderr)
        return 4
    answer = json.loads(posted.stdout)
    # The review is out: from here on nothing may look like a failure to send.
    listed = gh(f"{pull}/reviews/{answer['id']}/comments?per_page=100")
    ids = {} if listed.returncode else {(c["path"], c["body"]): c["id"] for c in json.loads(listed.stdout)}
    for f in filter(is_new, data["findings"]):
        f["comment_id"] = ids.get((f["path"], f["body"]), f"review-{answer['id']}")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(answer["html_url"])
    return 0


def main(args):
    if args[:1] not in (["preview"], ["send"]) or len(args) < 2:
        raise ValueError("usage: post_review.py preview | send, see the top of the file")
    if args[0] == "send" and args[2:] != ["--confirmed"]:
        raise ValueError("send needs --confirmed, given only after the user has said yes to the preview")
    path = Path(args[1])
    data = json.loads(path.read_text(encoding="utf-8"))
    decision = verdict(check(data["findings"]), data["skipped"], data["own_pr"])
    review = None
    if decision["event"]:
        diff = (path.parent / data["diff"]).read_text(encoding="utf-8", errors="replace")
        if not re.search(r"^diff --git ", diff, re.M):
            raise ValueError(f"{data['diff']} is not a plain git diff, write it with the command of step 10")
        review = payload(data["findings"], diff, decision["event"], data["head"], data["summary"])
    if args[0] == "preview":
        show(decision, review)
        return 0
    if not review:
        raise ValueError(f"nothing to send: {decision['why']}")
    return send(path, data, review)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
    except (KeyError, TypeError) as error:
        print(f"error: review.json is incomplete: {error!r}", file=sys.stderr)
    sys.exit(2)
