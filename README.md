<p align="center">
  <img src="assets/banner.svg" alt="couch-oncall: a TV showing a neon sunset over a city by the ocean, with a pop-up that says PR-134 is ready for review" width="820">
</p>

<p align="center">
  <b>Get a pop-up on your PS5 when your coding agent finishes or needs you.</b><br>
  Keep playing until it does.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/agents-Claude%20Code%20%C2%B7%20Codex%20%C2%B7%20Grok%20Build%20%C2%B7%20Cursor-d97757" alt="Agents: Claude Code, Codex, Grok Build, Cursor">
  <img src="https://img.shields.io/badge/platform-macOS-lightgrey" alt="macOS">
  <img src="https://img.shields.io/badge/console-PS5-1f6feb" alt="PS5">
  <img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="License">
</p>

<p align="center">
  <a href="#works-with">Works with</a> ·
  <a href="#install">Install</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#what-it-sends-and-when">What it sends</a> ·
  <a href="#approve-from-the-couch">Approve from the couch</a> ·
  <a href="#token-renewal">Token renewal</a> ·
  <a href="#caveats">Caveats</a> ·
  <a href="#disclaimer">Disclaimer</a>
</p>

---

You kick off a long task in your coding agent, pick up the controller, and then keep
glancing at the laptop. couch-oncall ends the glancing: when a session stops
or is blocked on a permission prompt, the console shows a pop-up over your
game, the same way it shows a message from a friend.

<!-- Demo video goes here: drag the file into the GitHub editor to get a link. -->

## Works with

| Agent | "Finished" | "Needs you" | Approve from the PS5 | Install |
|---|---|---|---|---|
| [Claude Code](#claude-code) | Yes | Yes | Shell commands, file edits | Plugin |
| [Codex](#codex) | Yes | Yes | Shell commands | Plugin |
| [Grok Build (terminal)](#grok-build-terminal) | Yes | Yes | No | One hook file |
| [Cursor](#cursor-the-grok-build-desktop-app) | Yes | No | No | One hook file |

The pop-up names the agent that sent it, for example "Codex finished".

## How it works

<p align="center">
  <img src="assets/how-it-works.svg" alt="Your coding agent fires a hook; couch-oncall checks you are online on a PS5 and sends a PSN message from your helper account; your PS5 shows a pop-up over the game; optionally you reply yes or no and the answer goes back to the agent" width="820">
</p>

A PS5 only shows pop-ups for messages from someone else, so a second, free PSN
account does the sending. The hook hands off to a background worker straight
away, so it never slows the agent down.

## Requirements

- macOS, with [`uv`](https://docs.astral.sh/uv/) and one of the
  [agents above](#works-with)
- A PS5 and your normal PSN account
- A second, free PSN account that does the sending (the setup walks you
  through it)

## Install

Pick your agent. The PSN side (helper account, token in `~/.psn_npsso`) is set
up once and shared by all of them.

### Claude Code

In Claude Code:

```
/plugin marketplace add AmitLaviDev/couch-oncall
/plugin install couch-oncall@couch-oncall
/couch-oncall:setup
```

`/couch-oncall:setup` guides you through creating the helper account, saving
its login token, and sending a test message.

**Where it runs is your choice.** Installed as above it is active in every
Claude Code session on the machine. To keep it to one project, install it from
that project's folder with local scope instead:

```bash
claude plugin marketplace add AmitLaviDev/couch-oncall
claude plugin install couch-oncall@couch-oncall --scope local
```

To try it for a single session without installing anything:

```bash
git clone https://github.com/AmitLaviDev/couch-oncall
claude --plugin-dir ./couch-oncall
```

### Codex

Needs Codex CLI 0.124 or newer (hooks became stable there).

```bash
codex plugin marketplace add AmitLaviDev/couch-oncall
codex plugin add couch-oncall@couch-oncall
```

Then, inside Codex:

1. Run `/hooks` and trust the two couch-oncall hooks. Codex skips hooks you
   have not reviewed, and asks again whenever the script changes.
2. Ask it to "set up couch-oncall" and follow the steps.

What is different from Claude Code:

- Codex has no separate "waiting for you" event, so the "Codex needs you"
  pop-up is sent from the approval hook.
- [Approve from the couch](#approve-from-the-couch) works for shell commands
  only. File edits always fall back to "Codex needs you".
- Codex shows its own approval prompt only after the hook returns. With
  approvals on, and while you are on the PS5, that can be up to three minutes.
- Summary headlines are written by Claude Code's `claude` command when it is
  installed. Without it you get the first sentence of Codex's reply.

Checked with Codex CLI 0.174: the finished pop-up arrives. Approving from the
PS5 has not been run live in Codex yet.

### Grok Build (terminal)

Clone the repo somewhere permanent, then point a Grok hook file at it:

```bash
git clone https://github.com/AmitLaviDev/couch-oncall ~/couch-oncall
mkdir -p ~/.grok/hooks
cat > ~/.grok/hooks/couch-oncall.json <<'JSON'
{
  "hooks": {
    "Stop": [
      { "hooks": [{ "type": "command", "timeout": 30,
        "command": "uv run --quiet --no-config \"$HOME/couch-oncall/scripts/couch_oncall.py\" --agent grok >/dev/null 2>&1 || true" }] }
    ],
    "Notification": [
      { "matcher": "permission_prompt",
        "hooks": [{ "type": "command", "timeout": 30,
        "command": "uv run --quiet --no-config \"$HOME/couch-oncall/scripts/couch_oncall.py\" --agent grok >/dev/null 2>&1 || true" }] }
    ]
  }
}
JSON
```

For the PSN setup, ask Grok to follow `~/couch-oncall/skills/setup/SKILL.md`.

What is different from Claude Code:

- Notifications only. Grok's hooks cannot answer an approval prompt, so
  [Approve from the couch](#approve-from-the-couch) is not available.
- Summary headlines are written by Claude Code's `claude` command when it is
  installed. Without it you get the first sentence of Grok's reply.

Checked with the `grok` command: the hook fires and the event is read
correctly.

### Cursor (the Grok Build desktop app)

Clone the repo somewhere permanent and add a small hook script:

```bash
git clone https://github.com/AmitLaviDev/couch-oncall ~/couch-oncall
mkdir -p ~/.cursor/hooks
cat > ~/.cursor/hooks/couch-oncall.sh <<'SH'
#!/bin/sh
# Must print nothing: Cursor reads a stop hook's output as its answer.
uv run --quiet --no-config "$HOME/couch-oncall/scripts/couch_oncall.py" --agent cursor >/dev/null 2>&1 || true
SH
chmod +x ~/.cursor/hooks/couch-oncall.sh
```

Then register it in `~/.cursor/hooks.json`. If the file already exists, add
the `stop` entry to it instead of replacing the file:

```json
{
  "version": 1,
  "hooks": {
    "stop": [{ "command": "./hooks/couch-oncall.sh" }]
  }
}
```

For the PSN setup, ask the agent to follow `~/couch-oncall/skills/setup/SKILL.md`.

What is different from Claude Code:

- "Cursor finished" only. Cursor has no event for "waiting for your approval",
  so there is no "needs you" pop-up and no
  [approve from the couch](#approve-from-the-couch).
- Cursor does not pass the reply text to the hook, so `summary` mode adds the
  folder name and nothing else.
- Cursor is a desktop app and may not see the same `PATH` as your terminal.
  If nothing arrives, replace `uv` in the script with the full path from
  `which uv`.

Checked with the desktop app, version 3.33: the hook fires and the event is
read correctly.

## What it sends, and when

A message goes out when the agent finishes a turn or is waiting on a permission
prompt, and **only while your main account is online on a PS5**. The rest of
the time it stays silent.

There are two message modes:

| Mode | Message | What leaves your machine |
|---|---|---|
| `generic` (default) | `Claude finished` / `Claude needs you` (or `Codex`, `Grok`, `Cursor`) | Nothing about your work (unless you switch on [approvals](#approve-from-the-couch)) |
| `summary` | `my-repo: PR-134 is ready for review` | The folder name and a one-line summary written by Haiku |

PSN messages are stored by Sony and also appear in the PS App. In `summary`
mode a line about your work goes through Sony's servers, from every project
you run the agent in. Leave it on `generic` if any of that work is private.

To switch:

```bash
echo summary > ~/.couch-oncall-mode   # opt in to summaries
rm ~/.couch-oncall-mode               # back to generic
```

## Approve from the couch

When you really want to talk, go to the computer. For approvals, you can also
reply from the PS5. This works in Claude Code and, for shell commands, in Codex.

With approvals switched on, a permission prompt becomes a question on your TV:

```
Bash: git push origin main - reply yes or no
```

Reply `yes` (or `y`) and the agent runs it. Reply `no` (or `n`) and the agent
is told it was denied. The dialog on your computer stays open the whole time, and
whichever answer comes first wins.

It is **off by default**:

```bash
echo on > ~/.couch-oncall-approvals         # approve shell commands from the PS5
echo on+files > ~/.couch-oncall-approvals   # also approve file edits (see below)
rm ~/.couch-oncall-approvals                # back to notifications only
```

### What you can approve

- **Short, plain shell commands.** The whole question must fit in 100
  characters, on one line, in plain ASCII, with no runs of spaces. That is
  what a PS5 pop-up was measured to show in full, and a `yes` must never
  cover text you could not see.
- **Nothing with unseen options.** A command that asks to run outside the
  sandbox or in the background is not offered.
- **File edits only with `on+files`**, and then you see the path only, for
  example `Edit: src/app.py`. The change itself is not visible from the
  console, so that `yes` is blind. A blind yes to a shell profile, a git hook
  or a settings file can run code later. Leave this off unless you accept that.
- **No other tools**, ever.

Anything that is not offered gets the normal `Claude needs you` pop-up, and
you approve it at the computer.

### How an answer is matched

- **Only your main account counts.** The account is remembered the first time
  a question is sent (in `~/.couch-oncall-recipient`) and nobody else is
  accepted afterwards. Delete that file if you change your main account.
- **Only a reply sent after the question**, and only `yes`, `y`, `no` or `n`.
  If you send both, `no` wins.
- **Only while the question is the latest pop-up.** If another couch-oncall
  message arrives after it, your reply is not used, because it is unclear
  which pop-up you were answering. Approve at the computer instead.
- **A `yes` approves that one action**, never "always allow".
- **No reply within three minutes** changes nothing; the dialog on your
  computer is still waiting.
- **One question at a time.** While one is pending, including for up to three
  minutes after you answered it at the keyboard, other sessions only notify.
- **Only while you are online on a PS5**, like notifications. Replies typed in
  the PS App on your phone count the same as replies from the console.

### Before you switch it on

- The command text (or file path) is sent through PlayStation Network and
  stored by Sony, **even in `generic` mode**, in every project where the
  plugin is active. A short command can contain a secret, such as a password
  on the command line. The pop-up does not say which project it is from.
- Anyone who can send messages from your main PSN account can approve
  commands on your computer. Protect that account, and the helper account
  too: use strong passwords and two-step verification on both.

Free-text replies ("yes, and also add tests") are not supported. An agent
does not treat text relayed by a plugin as coming from you, which is the right
call, so anything beyond yes or no still happens at the keyboard.

## Token renewal

The helper account's login token lasts about two months. When it expires you
get a Mac notification saying so. Run `/couch-oncall:setup` again (in other
agents, ask for the couch-oncall setup); it takes a minute.

The token lives in `~/.psn_npsso` (readable only by you) and is never part of
this repository.

## Troubleshooting

Run `/couch-oncall:setup` again. It checks the accounts, the token and whether
your console is online, and sends a test message.

Errors from the hook are written to `~/.couch-oncall.log`.

The message thread is created once and remembered in `~/.couch-oncall-group`.
If you delete the conversation on PSN and messages stop arriving, delete that
file so a new thread is made.

From a clone of this repository you can also run the script directly:

```bash
uv run scripts/couch_oncall.py --check          # accounts, PS5 status, mode
uv run scripts/couch_oncall.py --test "hello"   # send a message right now
```

No pop-up even though the test prints `sent`: on the PS5, open Settings,
Notifications, and allow pop-ups for Messages while playing.

## Caveats

- This uses an **unofficial** PlayStation Network API through the
  [PSNAWP](https://github.com/isFakeAccount/psnawp) library. Sony may change
  or block it, and automated use may be against their terms. The helper
  account is the one at risk, which is why it is separate from your main one.
- A new PSN account must sign in on a console once before it may send
  messages.

## Disclaimer

This is a hobby project, provided as is and with no warranty, as the
[license](LICENSE) says. You use it at your own risk.

- It is not affiliated with, endorsed by, or supported by Sony Interactive
  Entertainment, Anthropic, or the maker of any other agent it works with.
  PlayStation, PS5 and PSN are trademarks of Sony Interactive Entertainment;
  Claude is a trademark of Anthropic. Other names belong to their owners.
- It talks to PlayStation Network through an unofficial API. That may break
  Sony's terms of service, and Sony could restrict or ban an account that
  uses it. The author takes no responsibility for banned accounts, lost data,
  missed notifications, or anything else that follows from using it.
- You are responsible for what you send. In `summary` mode, text about your
  work leaves your machine; check that this is allowed before using it on
  anything that is not yours to share.

## Development

```bash
uv run --with pytest --with 'psnawp>=3.1,<4' pytest tests -q
```

See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request, and
[SECURITY.md](SECURITY.md) to report a security problem.
