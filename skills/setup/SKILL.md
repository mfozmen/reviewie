---
name: setup
description: Choose the language reviewie talks to you in and the language it writes review comments in. Runs by itself the first time on a machine.
---

# Setup

Ask one question at a time, and wait for each answer:

1. Which language should I use when I talk to you?
2. Which language should the review comments be written in?

Ask the first in the language the user is already using, the second in the language they
chose. Offer the likely ones and accept any other.

Write the answers to `~/.claude/reviewie/config.json`, creating the folder if needed:

```json
{"talk": "Turkish", "comments": "English"}
```

This holds for every project of this user on this machine. Say so in one line, and that
`/reviewie:setup` changes it.
