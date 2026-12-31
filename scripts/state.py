"""Remember what was reviewed, and decide what to read next time.

usage: python state.py plan <owner/repo/number> <head> <repo dir>
       python state.py files <repo dir> <since> <base> <head>
       python state.py save <base> <review.json>
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path


def path_for(key):
    if not re.fullmatch(r"([\w-]+)/(?!\.\.?/)([\w.-]+)/\d+", key, re.ASCII):
        raise ValueError(f"not owner/repo/number: {key!r}")
    owner, repo, number = key.lower().split("/")  # GitHub ignores case
    return Path.home() / ".claude" / "reviewie" / "state" / owner / repo / f"{number}.json"


def check(findings):
    for f in findings:
        if f.get("status") not in ("open", "resolved") or f.get("severity") not in ("critical", "normal"):
            raise ValueError(f"finding {f.get('id')!r} needs status open|resolved and severity critical|normal")
    return findings


def load(path):
    if not path.exists():
        return None
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        check(state["findings"])
        if not isinstance(state["head"], str) or not isinstance(state["skipped"], list):
            raise TypeError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValueError(f"cannot read the saved state, move it away to review from the start: {path}") from None
    return state


def git(repo_dir, *args):
    return subprocess.run(["git", "-C", repo_dir, *args], capture_output=True, text=True, encoding="utf-8")


def plan(state, head, repo_dir):
    if git(repo_dir, "cat-file", "-e", f"{head}^{{commit}}").returncode:
        raise ValueError(f"commit {head} is not in {repo_dir}; fetch it first")
    if state is None:
        return {"mode": "full", "since": None, "reason": "first review", "open": []}
    still_open = [f for f in state["findings"] if f["status"] == "open"]
    since = state["head"]
    if state["skipped"]:
        reason = "last time these steps did not run: " + ", ".join(state["skipped"])
        return {"mode": "full", "since": None, "reason": reason, "open": still_open}
    if since == head:
        return {"mode": "nothing", "since": since, "reason": "no new commit", "open": still_open}
    if git(repo_dir, "merge-base", "--is-ancestor", since, head).returncode:
        return {"mode": "full", "since": None, "reason": "the history was rewritten", "open": still_open}
    return {"mode": "incremental", "since": since, "reason": "new commits", "open": still_open}


def files_to_read(repo_dir, since, base, head):
    def names(span):
        got = git(repo_dir, "diff", "--name-only", "-z", span)
        if got.returncode:
            raise ValueError(got.stderr.strip().splitlines()[0])
        return set(got.stdout.split("\0")) - {""}

    # A merge of the base branch brings files that are not the pull request's work.
    return sorted(names(f"{since}..{head}") & names(f"{base}...{head}"))


def save(path, base, review):
    kept = {"head": review["head"], "base": base, "skipped": review["skipped"], "findings": check(review["findings"])}
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def main(args):
    if len(args) == 4 and args[0] == "plan":
        return plan(load(path_for(args[1])), args[2], args[3])
    if len(args) == 5 and args[0] == "files":
        return files_to_read(*args[1:])
    if len(args) == 3 and args[0] == "save":
        review = json.loads(Path(args[2]).read_text(encoding="utf-8"))
        path = path_for(f"{review['owner']}/{review['repo']}/{review['number']}")
        save(path, args[1], review)
        return {"saved": str(path)}
    raise ValueError("usage: state.py plan | files | save, see the top of the file")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(json.dumps(main(sys.argv[1:]), ensure_ascii=False))
    except (ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(2)
    except (KeyError, TypeError) as error:
        print(f"error: review.json is incomplete: {error!r}", file=sys.stderr)
        sys.exit(2)
