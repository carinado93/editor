import json
from types import SimpleNamespace

import pytest

from editor_app import claude
from editor_app.errors import UserError


def test_key_format_checked_before_network(monkeypatch, tmp_path):
    monkeypatch.setattr(claude, "ENV_FILE", tmp_path / ".env")
    with pytest.raises(UserError) as e:
        claude.save_key("hallo")
    assert "sk-ant-" in str(e.value)


def test_key_saved_to_env_file(monkeypatch, tmp_path):
    monkeypatch.setattr(claude, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(claude, "_check", lambda key: None)
    monkeypatch.delenv(claude.KEY_NAME, raising=False)
    claude.save_key("sk-ant-api03-" + "a" * 30 + "WXYZ")
    assert (tmp_path / ".env").read_text().startswith(claude.KEY_NAME + "=sk-ant-")
    assert claude.available() and claude.masked().endswith("WXYZ")
    claude.delete_key()
    assert not claude.available()


def test_ask_json_reads_structured_answer(monkeypatch):
    answer = {"scenes": ["A"], "caption": "c", "hashtags": ["#a"], "cover_text": "x", "shorts_title": "t"}
    resp = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(answer))])
    monkeypatch.setattr(claude, "_create", lambda **kw: resp)
    assert claude.ask_json("p", claude.REEL_SCHEMA) == answer


def test_refusal_is_explained(monkeypatch):
    resp = SimpleNamespace(stop_reason="refusal", content=[])
    monkeypatch.setattr(claude, "_create", lambda **kw: resp)
    with pytest.raises(UserError):
        claude.ask_json("p", claude.REEL_SCHEMA)


def test_schemas_are_strict():
    for sch in (claude.REEL_SCHEMA, claude.YOUTUBE_SCHEMA):
        assert sch["additionalProperties"] is False and set(sch["required"]) == set(sch["properties"])


def _err(cls_name, status, kind, message):
    import anthropic
    import httpx2
    resp = httpx2.Response(status, request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"),
                           json={"type": "error", "error": {"type": kind, "message": message}})
    return getattr(anthropic, cls_name)(message, response=resp, body=resp.json())


def _fake_client(monkeypatch, answer):
    calls = []

    def create(**kw):
        calls.append(kw)
        if isinstance(answer[0], Exception):
            raise answer[0]
        return answer[0]
    msgs = SimpleNamespace(create=create)
    client = SimpleNamespace(messages=msgs, beta=SimpleNamespace(messages=msgs))
    client.with_options = lambda **kw: client
    monkeypatch.setattr(claude, "_client", lambda key=None: client)
    monkeypatch.setattr(claude, "load_key", lambda: "sk-ant-api03-" + "a" * 30 + "WXYZ")
    claude._health.clear()
    return calls


def test_every_feature_gets_the_same_clear_message_for_an_expired_key_and_for_no_credit(monkeypatch, capsys):
    answer = [_err("AuthenticationError", 401, "authentication_error", "invalid x-api-key")]
    _fake_client(monkeypatch, answer)
    for call in (lambda: claude.ask_json("p", claude.REEL_SCHEMA), lambda: claude.chat([{"role": "user", "content": "hi"}], "s")):
        with pytest.raises(claude.ClaudeError) as e:
            call()
        assert e.value.code == "auth" and str(e.value) == claude.MSG_AUTH
        assert "no longer valid" in str(e.value) and "Settings" in str(e.value)
    assert "AuthenticationError" in capsys.readouterr().err                 # the full error is on the server console
    answer[0] = _err("BadRequestError", 400, "invalid_request_error", "Your credit balance is too low to access the Anthropic API.")
    with pytest.raises(claude.ClaudeError) as e:
        claude.ask_json("p", claude.REEL_SCHEMA)
    assert e.value.code == "billing" and str(e.value) == claude.MSG_BILLING and "no longer valid" not in str(e.value)
    import anthropic
    import httpx2
    answer[0] = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    with pytest.raises(claude.ClaudeError) as e:
        claude.ask_json("p", claude.REEL_SCHEMA)
    assert e.value.code == "network" and "internet" in str(e.value)


def test_settings_notice_an_expired_key_and_do_not_ask_claude_every_time(monkeypatch):
    ok = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Hi")])
    answer = [ok]
    calls = _fake_client(monkeypatch, answer)
    st = claude.status()
    assert st["configured"] and st["valid"] is True and st["masked"].endswith("WXYZ") and len(calls) == 1
    assert claude.status()["valid"] is True and len(calls) == 1             # cached for a few minutes
    answer[0] = _err("AuthenticationError", 401, "authentication_error", "invalid x-api-key")
    assert claude.status()["valid"] is True and len(calls) == 1             # still the cached answer …
    st = claude.status(force=True)                                          # … until the next check
    assert st["valid"] is False and st["code"] == "auth" and st["problem"] == claude.MSG_AUTH and len(calls) == 2
    claude._health["at"] -= claude.CHECK_SECONDS + 1                        # a few minutes later: checked again
    answer[0] = _err("BadRequestError", 400, "invalid_request_error", "Your credit balance is too low")
    st = claude.status()
    assert st["valid"] is False and st["code"] == "billing" and len(calls) == 3
    import anthropic
    import httpx2
    answer[0] = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    st = claude.status(force=True)
    assert st["valid"] is None and st["code"] == "network"                  # no internet says nothing about the key
    # a real call that fails with 401 marks the key at once, without waiting for the next check
    answer[0] = ok
    assert claude.status(force=True)["valid"] is True
    answer[0] = _err("AuthenticationError", 401, "authentication_error", "invalid x-api-key")
    with pytest.raises(claude.ClaudeError):
        claude.chat([{"role": "user", "content": "hi"}], "s")
    n = len(calls)
    assert claude.status()["valid"] is False and len(calls) == n


def test_without_a_key_nothing_is_checked(monkeypatch):
    monkeypatch.setattr(claude, "load_key", lambda: "")
    assert claude.status() == {"configured": False, "masked": "", "model": claude.MODEL, "valid": None, "code": "", "problem": ""}
