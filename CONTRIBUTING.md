# Contributing

Thanks for wanting to help. This is a small hobby project, so the rules are few.

## Run the tests

```bash
uv run --with pytest --with 'psnawp>=3.1,<4' pytest tests -q
```

They run on every pull request and must pass.

## Rules

- **No real PSN names, account ids or tokens** in code, tests, docs, issues or
  commits. Use `helper-account` and `main-account`.
- **Approval logic needs a test.** Anything that changes which questions are
  offered, or how a reply is matched, comes with a test for the unsafe case.
  When in doubt, the safe result is "do not approve".
- **Keep it small.** One script, standard library where possible, no new
  dependencies without a good reason.
- **macOS only for now.** Other platforms are welcome if you can test them.

## Adding an agent

Each agent is a few lines in `normalize()` in `scripts/couch_oncall.py`, which
reshapes that agent's hook event into the fields the rest of the script reads,
plus an install section in the README. Please capture a real event from the
agent and build the test from it, and say in the pull request what you ran
end to end.

## Security problems

See [SECURITY.md](SECURITY.md); please do not open a public issue for those.
