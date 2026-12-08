# Security

couch-oncall can approve shell commands on your computer from a PS5 reply, so
problems in how a question is built or how an answer is matched are taken
seriously.

## Reporting a problem

Please do not open a public issue. Use **Security → Report a vulnerability** on
this repository, which sends a private report to the maintainer.

Useful to include: the agent and its version, your approvals setting
(`on` or `on+files`), and the steps that led to the wrong result.

Never include your `~/.psn_npsso` token or your PSN account names in a report.

## What counts

- A command or file edit approved without a `yes` from the pinned main account
- A `yes` applied to something other than the question shown on the PS5
- A question that hides part of what it approves
- Anything that leaks the PSN token

Sony blocking or rate-limiting the unofficial API is expected behaviour, not a
vulnerability; see the [caveats](README.md#caveats).

Only the latest release is supported.
