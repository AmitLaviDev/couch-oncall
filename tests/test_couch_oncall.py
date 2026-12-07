import sys

sys.path.insert(0, "scripts")

from couch_oncall import (  # noqa: E402
    MAX_LEN,
    clean_headline,
    event_text,
    first_sentence,
    format_message,
    generic_text,
    headline_from_json,
    hook_message,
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
