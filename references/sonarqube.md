# SonarQube, local and up to date

On Git Bash, set `MSYS_NO_PATHCONV=1` before `docker run`.

## 1. Find one

- `docker ps -a --format '{{.Names}} {{.Image}} {{.Status}} {{.Ports}}'`, and keep the
  images whose name is `sonarqube`. A server that runs without Docker counts
  only when the user names it.
- `reviewie-sonarqube`: use it, with `docker start` first when it is stopped.
- Only another one: **ask first**, unless the user already answered in step 2 of the review.
  Name it, say whether it is running, and that reviewie
  adds one project to it and deletes that project afterwards. Yes: use it, and start it if
  it is stopped. Anything but a clear yes: leave it alone and start your own.
- None, or not allowed: start one. When 9000 is taken, use the next free port on the left side of
  `-p 127.0.0.1:<port>:9000`, and that port in every address that you call yourself. The
  scanner shares the container's network and keeps `localhost:9000`.

```
docker run -d --name reviewie-sonarqube --label reviewie -p 127.0.0.1:9000:9000 \
  -v reviewie-sonar-data:/opt/sonarqube/data \
  -v reviewie-sonar-extensions:/opt/sonarqube/extensions sonarqube:community
```

Ready when `/api/system/status` says `UP`, about a minute.

## 2. Is it up to date?

Compare `version` from `/api/system/status` with the newest tag that ends in
`-community` at
`https://hub.docker.com/v2/repositories/library/sonarqube/tags?name=community&page_size=10&ordering=last_updated`.
If Docker Hub does not answer, go on and say the version was not checked.

Outdated:

- `reviewie-sonarqube`: pull the new image, remove the container, start it again with
  the same volumes. If the status is `DB_MIGRATION_NEEDED`, call
  `POST /api/system/migrate_db` and wait for `UP`.
- Any other server: **ask first**, unless already answered. It holds the user's own projects and the upgrade
  cannot be undone. If the user says no, use it as it is and say so in the report.

## 3. Token

- `reviewie-sonarqube`: on first start change the `admin` password from `admin` to a
  random one with `POST /api/users/change_password`, create a token with
  `POST /api/user_tokens/generate`, and keep both in `~/.claude/reviewie/sonar.json`.
  Make that file readable by the user only (`chmod 600`).
- Any other server: ask the user to set `SONAR_TOKEN` themselves, with a user token
  that may create projects. Never ask for it in the chat, and never store it.

Pass the token through the environment only. Never print it, and never put it on a
command line.

## 4. Scan

The project key is `reviewie:<owner>:<repo>:<n>`, so that two reviews at once do not mix.
Never scan into another one. If it does not exist: `POST /api/projects/create?project=K&name=K`, then
`POST /api/new_code_periods/set?project=K&type=PREVIOUS_VERSION`.

Community Build cannot analyse a pull request, so scan twice, **always both and in this
order**, also on a repeated review:

1. the merge base, checked out in its own copy, with `sonar.projectVersion=<base sha>`;
   it needs no coverage report;
2. the head, with `sonar.projectVersion=<head sha>` and the coverage report from the
   test run.

```
docker run --rm --network container:<server container> -e SONAR_TOKEN \
  -v "<folder>:/usr/src" sonarsource/sonar-scanner-cli \
  -Dsonar.host.url=http://localhost:9000 -Dsonar.projectKey=<K> \
  -Dsonar.projectVersion=<sha> -Dsonar.scm.disabled=true \
  -Dsonar.qualitygate.wait=true <sources, tests, coverage>
```

- For a server outside Docker, drop `--network` and use `http://host.docker.internal:<port>`.
- Take sources, tests, exclusions and the coverage key from the repo's own
  `sonar-project.properties` or CI file. Overrule its project key, organization and host.
- `sonar.scm.disabled=true` is not optional. With git blame on, Sonar takes the PR's
  commits for old code, finds 0 new lines and turns green without checking anything.
- Java and Kotlin: build first, without the token, then use the scanner above with
  `sonar.java.binaries` and `sonar.java.libraries`.
- C# can only be scanned with `dotnet sonarscanner`, around the pull request's own build,
  which can then read the token. On `reviewie-sonarqube` that is fine. On any other server
  ask first, and on a no put `sonar` on `skipped`.
- A red gate makes the scanner exit with an error. Read the result anyway.

## 5. Read

```
python <plugin>/scripts/sonar.py --url <U> --project <K> --head <head sha> --code-lines <N>
```

`N`: lines the PR adds to source files Sonar analyses, tests and docs left out. Never
judge by the gate's colour: on small changes Sonar says OK and ignores the coverage
limit.

- `ran: false`: the scan did not check the change. Fix it, or list `sonar` as skipped.
- `ran: true, ok: false`: the change does not pass. Put the whole answer in `review.json`;
  `post_review.py` then gives no approval.
- Every one of `issues` on a line of the diff becomes a finding, quality problems too
  (complexity, duplication, dead code, naming), however small: Sonar lists only what this pull
  request brought in. Say in the comment what to change, not only the rule. Let the verifier
  check it; leave it out only when it is wrong, never because it is a nit. An issue outside
  the diff goes to the report only.
- `new_coverage` below 100: the tests agent explains the lines.

## 6. Clean up

Both scans are made again on every review, so nothing is worth keeping: when the review is
over, `POST /api/projects/delete?project=K`, only with the exact key from step 4. If the
server refuses, leave the project and tell the user its name.
