# /// script
# requires-python = ">=3.11"
# dependencies = ["psnawp>=3.1,<4"]
# ///
"""couch-oncall: PSN message to your PS5 when your coding agent finishes or is blocked."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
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
APPROVALS_FILE = Path.home() / ".couch-oncall-approvals"  # "on" = commands, "on+files" = file edits too
PIN_FILE = Path.home() / ".couch-oncall-recipient"  # account id allowed to answer, fixed at first use
GROUP_FILE = Path.home() / ".couch-oncall-group"  # "account_id group_id" of the message thread, created once
LOCK_FILE = Path.home() / ".couch-oncall-pending"  # the one question currently awaiting a PS5 answer
REPLY_WAIT = 180  # seconds to wait for an answer from the PS5
POLL_SECONDS = 5
LOCK_MAX_AGE = REPLY_WAIT + 30
ASK_SUFFIX = " - reply yes or no"
PATH_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
APPROVAL_MAX_LEN = 100  # measured on a PS5 pop-up, 2026-12: 100 narrow or wide characters show in full
SHOWN_BASH_KEYS = {"command", "description", "timeout"}  # any other option changes the action unseen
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
    who = event.get("agent") or "Claude"  # set by normalize() for other agents
    return {"Stop": f"{who} finished", "Notification": f"{who} needs you"}.get(event.get("hook_event_name"))


AGENTS = {"claude": "Claude", "codex": "Codex", "grok": "Grok", "cursor": "Cursor"}  # name on the command line -> name in the pop-up
NO_NOTIFICATION = {"codex"}  # agents with no "waiting for approval" notification event of their own


def normalize(event: dict, agent: str) -> dict:
    """Another agent's hook payload, reshaped to Claude Code's. Codex already uses the same fields."""
    if agent != "claude":
        event["agent"] = AGENTS[agent]
    if agent == "grok":  # Grok Build: camelCase keys, plus Stop events that are not the end of a turn
        event.setdefault("session_id", event.get("sessionId"))
        event.setdefault("last_assistant_message", event.get("lastAssistantMessage"))
        stopped = event.get("hook_event_name") == "Stop"
        if event.get("subagentType") or (stopped and event.get("reason", "end_turn") != "end_turn"):
            event["hook_event_name"] = None  # a subagent's stop, or the extra Stop at session end
    if agent == "cursor":  # its own event names, no cwd, no reply text; "aborted" means the user stopped it
        done = event.get("hook_event_name") == "stop" and event.get("status") != "aborted"
        event["hook_event_name"] = "Stop" if done else None
        event.setdefault("session_id", event.get("conversation_id"))
        event.setdefault("cwd", next(iter(event.get("workspace_roots") or []), None))
    return event


def split_agent(argv: list[str]) -> tuple[str | None, list[str]]:
    """Takes `--agent NAME` out of the arguments. The agent is None when the name is missing or unknown."""
    if "--agent" not in argv:
        return "claude", argv
    i = argv.index("--agent")
    name = argv[i + 1] if i + 1 < len(argv) else None
    return (name if name in AGENTS else None), argv[:i] + argv[i + 2 :]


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
        return clean_headline(event.get("message") or "") or generic_text(event)
    if kind != "Stop":
        return None
    reply = (event.get("last_assistant_message") or "").strip()
    if not reply:
        return generic_text(event)
    try:
        headline = clean_headline(summarize(reply))
    except Exception:  # timeout, missing CLI, non-zero exit: fall back
        headline = ""
    return headline or first_sentence(reply) or generic_text(event)


def approvals_mode(path: Path = APPROVALS_FILE) -> str:
    """"off", "commands" (file contains on) or "files" (file contains on+files)."""
    try:
        return {"on": "commands", "on+files": "files"}.get(path.read_text().strip(), "off")
    except (OSError, UnicodeDecodeError):
        return "off"


def approval_question(
    tool_name: str, tool_input: dict, files: bool = False, limit: int = APPROVAL_MAX_LEN
) -> str | None:
    """The question to show on the PS5, or None when remote approval must not be offered.

    Offered only when the pop-up shows everything that decides what runs: a short,
    single-line, plain-ASCII command with no padding and no unseen options.
    File tools show the path only, so they need the separate "on+files" opt-in.
    """
    if not isinstance(tool_input, dict):
        return None
    if tool_name == "Bash":
        if not set(tool_input) <= SHOWN_BASH_KEYS:
            return None  # e.g. dangerouslyDisableSandbox, run_in_background
        detail = tool_input.get("command")
    elif tool_name in PATH_TOOLS and files:
        detail = tool_input.get("file_path") or tool_input.get("notebook_path")
    else:
        return None
    if not isinstance(detail, str) or not detail or detail != detail.strip():
        return None
    if not (detail.isascii() and detail.isprintable()) or "  " in detail:
        return None  # look-alike, invisible or blank characters; text pushed off screen
    if ASK_SUFFIX.strip(" -") in detail.lower():
        return None  # must not be able to fake the end of the question
    question = f"{tool_name}: {detail}{ASK_SUFFIX}"
    return question if len(question) <= limit else None


def parse_reply(body: str) -> str | None:
    """"allow" for yes/y, "deny" for no/n, None for anything else."""
    word = body.strip().lower().rstrip(".!")
    return {"yes": "allow", "y": "allow", "no": "deny", "n": "deny"}.get(word)


def _stamp(message) -> int | None:
    try:
        return int(message["createdTimestamp"])
    except (KeyError, TypeError, ValueError):
        return None


def _sender(message) -> str | None:
    try:
        return message["sender"]["accountId"]
    except (KeyError, TypeError):
        return None


def pick_reply(messages: list, sender_id: str, after_ms: int) -> str | None:
    """The main account's answer after the question. Any no wins over a yes."""
    answers = set()
    for m in messages:
        stamp = _stamp(m)
        if stamp is None or stamp <= after_ms or _sender(m) != sender_id:
            continue
        if m.get("messageType") == 1 and isinstance(m.get("body"), str):
            answers.add(parse_reply(m["body"]))
    return "deny" if "deny" in answers else "allow" if "allow" in answers else None


def decide(messages: list, sender_id: str, asked_ms: int) -> str | None:
    """"allow", "deny", "ambiguous" or None (keep waiting).

    A yes is only trusted while our question is the last pop-up the helper sent;
    if any other message followed it, the user may have been answering that one.
    """
    for m in messages:
        stamp = _stamp(m)
        if stamp is not None and stamp > asked_ms and _sender(m) != sender_id:
            return "ambiguous"
    return pick_reply(messages, sender_id, asked_ms)


def permission_output(decision: str) -> dict:
    body = {"behavior": decision}
    if decision == "deny":
        body["message"] = "Denied from the PS5"
    return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": body}}


def cached_group(path: Path, account_id: str) -> str | None:
    """The message thread id saved for this recipient, or None."""
    try:
        saved_for, group_id = path.read_text().split()
    except (OSError, ValueError):
        return None
    return group_id if saved_for == account_id else None


def recipient_pinned(path: Path, account_id: str) -> bool:
    """Remember who may answer at the first question; refuse anyone else afterwards.

    Without this, someone controlling the helper account could swap its friend
    and receive, and answer, the questions themselves.
    """
    try:
        return path.read_text().strip() == account_id
    except FileNotFoundError:
        path.write_text(account_id)
        return True
    except (OSError, UnicodeDecodeError):
        return False


def _session_of(owner: str) -> str:
    session, sep, _ = owner.rpartition(":approval-")
    return session if sep else owner


def lock_owner(path: Path, now: float, max_age: float) -> str | None:
    """Who holds the pending-question lock ("<session>:approval-<pid>"), or None if free or stale."""
    try:
        owner, stamp = path.read_text().split("\n")[:2]
        return owner if 0 <= now - float(stamp) <= max_age else None
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def try_lock(path: Path, owner: str, now: float, max_age: float) -> bool:
    """Take the lock unless another session holds it. A session may replace its own lock.

    ponytail: check-then-write, not atomic. Two sessions asking in the same instant can
    both win; decide() then sees two pop-ups and answers neither, so the race is safe.
    """
    current = lock_owner(path, now, max_age)
    if current and _session_of(current) != _session_of(owner):
        return False
    path.write_text(f"{owner}\n{now}")
    return True


def release_lock(path: Path, owner: str) -> None:
    try:
        if path.read_text().split("\n")[0] == owner:
            path.unlink()
    except (OSError, UnicodeDecodeError):
        pass


def clear_session_lock(path: Path, session: str, now: float, max_age: float) -> None:
    """Drop this session's older question: a new prompt means it has moved on."""
    current = lock_owner(path, now, max_age)
    if current and _session_of(current) == session:
        release_lock(path, current)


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
            shutil.which("claude") or "claude", "-p", "--model", "haiku", "--no-session-persistence",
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
        encoding="utf-8",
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
    thread(psn, user).send_message(text)


def thread(psn, user):
    """The message thread with the recipient.

    PSN rate-limits creating a thread, and psnawp creates one on every
    group(users_list=...) call, so create it once and reuse its id.
    ponytail: a thread deleted on PSN is not detected; delete GROUP_FILE to make a new one.
    """
    group_id = cached_group(GROUP_FILE, user.account_id)
    if group_id:
        return psn.group(group_id=group_id)
    group = psn.group(users_list=[user])
    GROUP_FILE.write_text(f"{user.account_id} {group.group_id}")
    return group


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
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")


def notify_desktop(text: str) -> None:
    """Best-effort desktop notice on the computer; never raises."""
    if sys.platform == "darwin":
        cmd = ["osascript", "-e", f'display notification "{text}" with title "couch-oncall"']
    else:
        cmd = ["notify-send", "couch-oncall", text]
    try:
        subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    except (OSError, subprocess.SubprocessError):
        pass


def report(exc: Exception) -> None:
    """A notifier must never disturb the session it reports on: log, and nag about the token once a day."""
    log(traceback.format_exc().strip().splitlines()[-1])
    if is_token_error(exc) and should_nag(NAG_FILE, time.strftime("%Y-%m-%d")):
        notify_desktop("PSN token expired - run /couch-oncall:setup")


def read_event() -> dict:
    return json.loads(sys.stdin.buffer.read().decode("utf-8"))


def stop_after(seconds: int) -> None:
    """Hard deadline for a worker (psnawp requests have no timeout)."""
    timer = threading.Timer(seconds, lambda: os._exit(0))
    timer.daemon = True
    timer.start()


def pending_for(session: str) -> bool:
    owner = lock_owner(LOCK_FILE, time.time(), LOCK_MAX_AGE)
    return bool(owner) and _session_of(owner) == session


def run_hook(agent: str = "claude") -> None:
    try:
        event = normalize(read_event(), agent)
        if generic_text(event) is None:
            return
        session = str(event.get("session_id") or "")
        if event.get("hook_event_name") == "Notification" and pending_for(session):
            return  # the approval question for this prompt is already on the PS5
        psn = psn_client()
        user = recipient(psn)
        msg = hook_message(event, read_mode(), lambda: is_on_ps5(user.get_presence()), summarize)
        if msg:
            send(psn, user, msg)
    except Exception as exc:
        report(exc)


def holds_lock(owner: str) -> bool:
    return lock_owner(LOCK_FILE, time.time(), LOCK_MAX_AGE) == owner


def wait_for_answer(group, sender_id: str, asked_ms: int, owner: str) -> str | None:
    """Poll the thread until there is an answer, the wait runs out, or the lock is lost."""
    deadline = time.time() + REPLY_WAIT
    while time.time() < deadline:
        time.sleep(POLL_SECONDS)
        if not holds_lock(owner):
            return None  # this session has since asked a newer question
        found = decide(group.get_conversation(limit=10).get("messages", []), sender_id, asked_ms)
        if found and not holds_lock(owner):
            return None  # lost the lock while reading: the answer may be for the newer question
        if found:
            return found
    return None


def run_permission(agent: str = "claude") -> None:
    """PermissionRequest hook: ask on the PS5 and print allow/deny. Silence means "no decision".

    Claude Code separately fires a Notification when its prompt appears. Agents that do not
    (NO_NOTIFICATION) get a plain "needs you" from here whenever no question was put to the PS5.
    """
    owner = None
    ping = False
    try:
        event = read_event()
        ping = agent in NO_NOTIFICATION
        session = str(event.get("session_id") or "unknown")
        clear_session_lock(LOCK_FILE, session, time.time(), LOCK_MAX_AGE)
        mode = approvals_mode(APPROVALS_FILE)
        if mode == "off":
            return
        question = approval_question(
            str(event.get("tool_name") or ""), event.get("tool_input"), files=mode == "files"
        )
        if question is None:
            return
        owner = f"{session}:approval-{os.getpid()}"
        if not try_lock(LOCK_FILE, owner, time.time(), LOCK_MAX_AGE):
            owner = None
            return
        psn = psn_client()
        user = recipient(psn)
        if not recipient_pinned(PIN_FILE, user.account_id):
            raise RuntimeError(
                f"approvals refused: the helper account's friend is not the account pinned in {PIN_FILE}"
            )
        if not is_on_ps5(user.get_presence()):
            return
        group = thread(psn, user)
        if not holds_lock(owner):
            ping = False  # its pop-up would make the newer question ambiguous
            return  # a newer question took over while we were logging in: do not send a stale one
        ping = False
        asked = int(group.send_message(question)["createdTimestamp"])  # no timestamp, no decision
        decision = wait_for_answer(group, user.account_id, asked, owner)
        if decision in ("allow", "deny"):
            print(json.dumps(permission_output(decision)))
    except Exception as exc:
        ping = False
        report(exc)
    finally:
        if owner:
            release_lock(LOCK_FILE, owner)
        if ping:
            detach(json.dumps({**event, "hook_event_name": "Notification"}).encode(), agent)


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
            print("approve from the PS5:", approvals_mode())
        return 0
    except Exception as exc:
        if is_token_error(exc):
            print(f"PSN token missing or expired ({TOKEN_FILE}). Run /couch-oncall:setup.")
        else:
            print(f"problem: {exc}")
        return 1


# Keep the worker alive after the hook returns: it gets its own session.
DETACHED = {"start_new_session": True}


USAGE = (
    'usage: couch_oncall.py [--check | --test "<text>"]  (no arguments: hook mode, JSON on stdin)\n'
    f"       hook mode takes --agent {'|'.join(AGENTS)} (default claude)"
)


def detach(payload: bytes, agent: str) -> None:
    """Hand a hook event to a background copy that outlives this process."""
    worker = subprocess.Popen(
        [sys.executable, __file__, "--deliver", "--agent", agent],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **DETACHED,
    )
    worker.stdin.write(payload)
    worker.stdin.close()


def main(argv: list[str]) -> int:
    if is_child():
        return 0
    agent, argv = split_agent(argv)
    if agent is None:
        print(USAGE)
        return 2
    if argv[:1] == ["--check"] or (argv[:1] == ["--test"] and len(argv) == 2):
        return run_cli(argv)
    if argv == ["--deliver"]:
        stop_after(WORKER_DEADLINE)
        run_hook(agent)
        return 0
    if argv == ["--permission"]:
        stop_after(REPLY_WAIT + 60)
        run_permission(agent)
        return 0
    if argv:
        print(USAGE)
        return 2
    # Hook mode: hand the event to a detached copy and return at once, so the
    # session is never delayed and a headless run cannot kill the send at exit.
    detach(sys.stdin.buffer.read(), agent)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
