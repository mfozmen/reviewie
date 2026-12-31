"""Decide what to read, from the commit of the user's last review on GitHub.

Run it inside the clone. Commits are full or short commit ids.

usage: python history.py plan <since> <head>
       python history.py files <since> <base> <head>
"""
import json
import re
import subprocess
import sys


def commit(text):
    # Anything else could be read by git as an option.
    if not re.fullmatch(r"[0-9a-f]{7,64}", text):
        raise ValueError(f"not a commit id: {text!r}")
    return text


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8")


def plan(since, head):
    if git("cat-file", "-e", f"{head}^{{commit}}").returncode:
        raise ValueError(f"commit {head} is not in this clone; fetch it first")
    if since == head:
        return {"mode": "nothing", "since": since, "reason": "no new commit"}
    if git("merge-base", "--is-ancestor", since, head).returncode:
        return {"mode": "full", "since": None, "reason": "the history was rewritten"}
    return {"mode": "incremental", "since": since, "reason": "new commits"}


def files_to_read(since, base, head):
    def names(span):
        got = git("diff", "--name-only", "-z", span)
        if got.returncode:
            raise ValueError(got.stderr.strip().splitlines()[0])
        return set(got.stdout.split("\0")) - {""}

    # A merge of the base branch brings files that are not the pull request's work.
    return sorted(names(f"{since}..{head}") & names(f"{base}...{head}"))


def main(args):
    if len(args) == 3 and args[0] == "plan":
        return plan(*map(commit, args[1:]))
    if len(args) == 4 and args[0] == "files":
        return files_to_read(*map(commit, args[1:]))
    raise ValueError("usage: history.py plan | files, see the top of the file")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(json.dumps(main(sys.argv[1:]), ensure_ascii=False))
    except (ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(2)
