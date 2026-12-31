# reviewie

A Claude Code plugin that reviews a GitHub pull request the way a careful colleague does:
it explains the change, runs it, checks whether the tests would catch a bug, and posts one
review after you say yes.

## Install

```
/plugin marketplace add mfozmen/devkit
/plugin install reviewie@devkit
```

This also installs [testsie](https://github.com/mfozmen/testsie) and
[commentie](https://github.com/mfozmen/commentie), which reviewie uses.

The review agents run on Sonnet to keep the cost down; the rest uses the model of your
session.

You need `git`, [`gh`](https://cli.github.com) signed in, Python 3, and Docker for
SonarQube.

## Use

```
/reviewie:review https://github.com/owner/repo/pull/123
```

It works from any folder. A number is enough inside a clone of the repo, and with nothing
it takes the pull request of the current branch.

The first time, it asks which language to talk to you in and which one to write comments
in. `/reviewie:setup` changes them.

## What happens

1. **Explains** the pull request in simple sentences, as to someone new to the project, asks
   what it needs to know, and waits for your answer. Then it runs without stopping.
2. **Builds and tests** it in a private clone. Your own checkout is not touched.
3. **Reviews** it with separate agents: correctness, security, every test case, mutation
   testing, code comments.
4. **Scans** it with a local SonarQube, yours if you allow it or its own in Docker, and checks
   changed dependencies with OSV-Scanner.
5. **Tries it end to end** with real calls.
6. **Checks each finding again** and drops what it cannot prove.
7. **Shows you** what the pull request does, the verdict and every comment. Nothing is sent before your yes.

| Result | Sent |
|---|---|
| A critical finding | Request changes, with inline comments |
| Other findings, SonarQube's quality issues too | Comment, with inline comments |
| Nothing important | Approve, without text |
| A check could not run | No approval, unless you accept that |

GitHub allows only comments on your own pull request.

## After new commits

Run it again. It reads only what is new since your last review on GitHub, checks
whether earlier findings are fixed, and never posts one twice. Tests, coverage and SonarQube still look at the whole pull
request, because a new commit can break old code.

## What it asks first

- Before it runs code from someone without write access to the repo.
- Before an end-to-end call that changes anything outside your machine.
- Before it uses, and before it upgrades, a SonarQube it did not create. If you say no, it
  starts its own.

It never pushes, merges or changes the pull request's code.

## Limits

- GitHub only.
- SonarQube Community has no data-flow security analysis. The security agent reads for the
  same problems and does not fully replace it.

Your two languages and the login of its own SonarQube are kept in `~/.claude/reviewie`.
Nothing is kept per pull request: what you reviewed is read from GitHub, so it works from any
machine. A review that sent nothing leaves no trace, and the next one starts over.

## Development

```
python -m unittest discover tests
claude plugin validate --strict .
```

`evals/` holds a small pull request with planted problems, and `evals/expected.json` says
what the plugin should find. The comparison is done by eye.

## Releasing

Set the same version in `package.json` and `.claude-plugin/plugin.json`, merge, then
`gh release create vX.Y.Z --generate-notes`. The `publish` workflow tests the tag and
publishes it to npm.

## Licence

MIT
