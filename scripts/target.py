"""Turn a pull request link or number into owner, repo and number.

usage: python target.py <link | number> [current owner/repo]
"""
import json
import re
import sys

NAME = r"(?!\.\.?/)[\w.-]+"
LINK = re.compile(rf"(?:https?://)?(?:www\.)?github\.com/({NAME})/({NAME})/pull/(\d+)(?:[/?#].*)?", re.ASCII | re.I)


def parse(text, current):
    text = text.strip().strip("<>")
    link = LINK.fullmatch(text)
    if link:
        return {"owner": link[1], "repo": link[2], "number": int(link[3])}
    number = re.fullmatch(r"#?(\d+)", text, re.ASCII)
    if number and current:
        owner, repo = current.split("/")
        return {"owner": owner, "repo": repo, "number": int(number[1])}
    if number:
        raise ValueError("a number needs a current repo; give the link of the pull request")
    raise ValueError(f"not a GitHub pull request link or number: {text!r}")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    try:
        print(json.dumps(parse(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None)))
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(2)
