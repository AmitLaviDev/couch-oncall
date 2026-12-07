# /// script
# requires-python = ">=3.11"
# dependencies = ["psnawp>=3.1,<4"]
# ///
"""couch-oncall: PSN message to your PS5 when Claude Code finishes or is blocked."""

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from collections.abc import Callable
from pathlib import Path

MAX_LEN = 100  # total message length; tune against what the PS5 pop-up shows
HAIKU_TIMEOUT = 20  # seconds
WORKER_DEADLINE = 120  # seconds before a stuck background send is killed
TOKEN_FILE = Path.home() / ".psn_npsso"
LOG_FILE = Path.home() / ".couch-oncall.log"
NAG_FILE = Path.home() / ".couch-oncall-nagged"
MODE_FILE = Path.home() / ".couch-oncall-mode"  # contains "summary" to opt in


def read_mode(path: Path = MODE_FILE) -> str:
    """"summary" only when explicitly chosen; anything else is the private default."""
    try:
        return "summary" if path.read_text().strip() == "summary" else "generic"
    except OSError:
        return "generic"


def should_nag(stamp: Path, today: str) -> bool:
    """True at most once per day; remembers the day in the stamp file."""
    try:
        if stamp.read_text().strip() == today:
            return False
    except (OSError, UnicodeDecodeError):
        pass
    stamp.write_text(today)
    return True


def headline_from_json(stdout: str) -> str:
    """The text from `claude -p --output-format json`; ValueError on any error result.

    A logged-out CLI prints "Not logged in" and still exits 0, so the exit code
    alone would let that text through as a headline.
    """
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("headline call did not return JSON") from exc
    # Claude Code 2.1.337 prints a list of events ending in the result; older builds print the result alone.
    events = data if isinstance(data, list) else [data]
    result = next((e for e in reversed(events) if isinstance(e, dict) and e.get("type") == "result"), None)
    if result is None or result.get("is_error") or not isinstance(result.get("result"), str):
        raise ValueError("headline call failed")
    return result["result"]


def generic_text(event: dict) -> str | None:
    """Fixed wording that says nothing about the work; None for ignored events."""
    return {"Stop": "Claude finished", "Notification": "Claude needs you"}.get(event.get("hook_event_name"))


def is_child() -> bool:
    """True inside our own Haiku run, whose Stop hook must not notify again."""
    return bool(os.environ.get("COUCH_ONCALL_CHILD"))


def clean_headline(raw: str) -> str:
    """First non-empty line, without surrounding quotes."""
    for line in raw.splitlines():
        line = line.strip().strip("\"'“”").strip()
        if line:
            return line
    return ""


def first_sentence(text: str) -> str:
    line = clean_headline(text)
    match = re.match(r"(.*?[.!?])(\s|$)", line)
    return match.group(1) if match else line


def format_message(folder: str, headline: str, limit: int = MAX_LEN) -> str:
    msg = f"{folder}: {headline}"
    return msg if len(msg) <= limit else msg[: limit - 1] + "…"


def is_on_ps5(presence: dict) -> bool:
    info = presence.get("basicPresence", {}).get("primaryPlatformInfo", {})
    return info.get("onlineStatus") == "online" and info.get("platform") == "PS5"


def pick_recipient(friend_ids: list[str]) -> str | None:
    return friend_ids[0] if len(friend_ids) == 1 else None


def event_text(event: dict, summarize: Callable[[str], str]) -> str | None:
    """Headline for a hook event, or None for events we ignore."""
    kind = event.get("hook_event_name")
    if kind == "Notification":
        return clean_headline(event.get("message") or "") or "Claude needs you"
    if kind != "Stop":
        return None
    reply = (event.get("last_assistant_message") or "").strip()
    if not reply:
        return "Claude finished"
    try:
        headline = clean_headline(summarize(reply))
    except Exception:  # timeout, missing CLI, non-zero exit: fall back
        headline = ""
    return headline or first_sentence(reply) or "Claude finished"


def hook_message(
    event: dict, mode: str, on_ps5: Callable[[], bool], summarize: Callable[[str], str]
) -> str | None:
    """The message to send for a hook event, or None to stay silent."""
    generic = generic_text(event)
    if generic is None or not on_ps5():  # presence before any model call
        return None
    if mode != "summary":
        return generic
    folder = Path(event.get("cwd") or ".").name
    return format_message(folder, event_text(event, summarize) or generic)


# --- everything below talks to the outside world; verified by hand, not unit tests ---

HAIKU_PROMPT = (
    "Write one headline, at most 70 characters, telling a developer who is away "
    "from the keyboard what just happened in this coding session and whether they "
    "are needed. Plain text only: no quotes, no emoji, no preamble."
)
TOKEN_ERRORS = {"PSNAWPAuthenticationError", "PSNAWPInvalidTokenError", "PSNAWPUnauthorizedError"}


def summarize(reply: str) -> str:
    # Hook input: Claude Code 2.1.337 passes the final reply as last_assistant_message.
    # ponytail: first 4000 chars only; a headline rarely needs the tail of a long reply.
    out = subprocess.run(
        [
            "claude", "-p", "--model", "haiku", "--no-session-persistence",
            "--output-format", "json",
            # a bare text-in, text-out call: no hooks, tools, MCP servers or skills
            "--settings", '{"disableAllHooks":true}',
            "--tools", "",
            "--strict-mcp-config",
            "--disable-slash-commands",
            HAIKU_PROMPT,
        ],
        input=reply[:4000],
        capture_output=True,
        text=True,
        timeout=HAIKU_TIMEOUT,
        check=True,
        cwd=tempfile.gettempdir(),
        env={**os.environ, "COUCH_ONCALL_CHILD": "1"},  # stops our own Stop hook recursing
    )
    return headline_from_json(out.stdout)


def is_token_error(exc: Exception) -> bool:
    return isinstance(exc, FileNotFoundError) or type(exc).__name__ in TOKEN_ERRORS


def psn_client():
    from psnawp_api import PSNAWP  # lazy: unit tests need no network or dependency

    return PSNAWP(TOKEN_FILE.read_text().strip())


def friends(psn) -> list:
    return list(psn.me().friends_list())


def send(psn, user, text: str) -> None:
    psn.group(users_list=[user]).send_message(text)


def recipient(psn):
    """The helper account's only friend; raises with a plain reason otherwise."""
    users = friends(psn)
    name = pick_recipient([u.online_id for u in users])
    if name is None:
        raise RuntimeError(
            f"the helper account must have exactly one friend (your main account); it has {len(users)}"
        )
    return users[0]


def log(text: str) -> None:
    with LOG_FILE.open("a") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")


def run_hook() -> None:
    try:
        event = json.load(sys.stdin)
        if generic_text(event) is None:
            return
        psn = psn_client()
        user = recipient(psn)
        msg = hook_message(event, read_mode(), lambda: is_on_ps5(user.get_presence()), summarize)
        if msg:
            send(psn, user, msg)
    except Exception as exc:  # a notifier must never disturb the session it reports on
        log(traceback.format_exc().strip().splitlines()[-1])
        if is_token_error(exc) and should_nag(NAG_FILE, time.strftime("%Y-%m-%d")):
            subprocess.run(
                ["osascript", "-e",
                 'display notification "PSN token expired - run /couch-oncall:setup" with title "couch-oncall"'],
                check=False,
            )


def run_cli(args: list[str]) -> int:
    try:
        psn = psn_client()
        print("helper account:", psn.me().online_id)
        user = recipient(psn)
        print("recipient:", user.online_id)
        if args[0] == "--test":
            send(psn, user, args[1])
            print("sent")
        else:
            on = is_on_ps5(user.get_presence())
            print("on a PS5 right now:", "yes" if on else "no (messages are skipped until they are)")
            print("message mode:", read_mode())
        return 0
    except Exception as exc:
        if is_token_error(exc):
            print(f"PSN token missing or expired ({TOKEN_FILE}). Run /couch-oncall:setup.")
        else:
            print(f"problem: {exc}")
        return 1


def main(argv: list[str]) -> int:
    if is_child():
        return 0
    if argv[:1] == ["--check"] or (argv[:1] == ["--test"] and len(argv) == 2):
        return run_cli(argv)
    if argv == ["--deliver"]:
        signal.alarm(WORKER_DEADLINE)  # psnawp requests have no timeout of their own
        run_hook()
        return 0
    if argv:
        print('usage: couch_oncall.py [--check | --test "<text>"]  (no arguments: hook mode, JSON on stdin)')
        return 2
    # Hook mode: hand the event to a detached copy and return at once, so the
    # session is never delayed and a headless run cannot kill the send at exit.
    worker = subprocess.Popen(
        [sys.executable, __file__, "--deliver"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    worker.stdin.write(sys.stdin.buffer.read())
    worker.stdin.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
