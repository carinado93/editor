"""Give me 1 minute: subtitles and word times, layout rules, planner (rules + Claude + learning), every effect,
sound, thumbnail/texts, the order plan → stills → approval → render, and a real render of a small video."""
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from editor_app import media
from editor_app.errors import UserError
from editor_app.give_minute import analysis, builders, effects, extras, planner, render, sound, source, srt, store
from editor_app.give_minute.draw import Ctx

EX = Path(__file__).resolve().parents[2] / "vorlagen" / "give-me-1-minute"
NO_FB = {"rules": [], "corrections": {}}


def ex_words(name="beispiel_starting_over.srt"):
    return srt.words(srt.parse((EX / name).read_text(encoding="utf-8-sig")))


@pytest.fixture()
def data(tmp_path, monkeypatch):
    """Projects and learning files in a temp folder; no Claude key; hashtags are not 'learned' into her data."""
    from editor_app import claude, config, meta, projects
    monkeypatch.setattr(config, "PROJECTS_DIR", tmp_path / "projekte")
    monkeypatch.setattr(projects, "PROJECTS_DIR", tmp_path / "projekte")
    (tmp_path / "projekte").mkdir()
    monkeypatch.setattr(planner, "DATA", tmp_path)
    monkeypatch.setattr(claude, "available", lambda: False)
    monkeypatch.setattr(meta, "learn_hashtags", lambda *a, **k: None)
    return tmp_path


class FakeMasks:
    """A 'person' in the middle of the picture."""

    def ensure(self, frames, progress=None):
        pass

    def path(self, fi):
        return Path(__file__)                              # "is cached"

    def get(self, fi, W, H):
        m = np.zeros((H, W, 1), np.float32)
        m[H // 4:, W * 3 // 8:W * 5 // 8] = 1.0
        return m


def renderer(tl, W=640, H=360, dur=60.0, face=(0.42, 0.25, 0.16, 0.28), masks=None):
    faces = analysis.FaceTrack([[t, face[0] * W, face[1] * H, face[2] * W, face[3] * H] for t in np.arange(0, dur + 1, 0.5)], W, H)
    return render.Renderer(tl, W, H, 30.0, dur, faces, analysis.DarkMap([[255]]), masks or FakeMasks())


def grey(W=640, H=360):
    return np.full((H, W, 3), (150, 140, 130), np.uint8)


# ---------------------------------------------------------------- subtitles and word times

def test_srt_parsing_tolerates_bom_crlf_and_tags():
    text = "﻿1\r\n00:00:00,000 --> 00:00:02,000\r\n<i>give me</i> one minute\r\n\r\n2\r\n00:00:02,500 --> 00:00:04,000\r\nand I will\r\nchange it\r\n\r\n"
    e = srt.parse(text)
    assert [x["text"] for x in e] == ["give me one minute", "and I will change it"]
    assert (e[0]["s"], e[0]["e"], e[1]["s"]) == (0.0, 2.0, 2.5)
    with pytest.raises(UserError):
        srt.parse("nothing here")


def test_word_times_are_estimated_inside_their_entry_and_in_order():
    ws = srt.words(srt.parse("1\n00:00:01,000 --> 00:00:03,000\nhi extraordinary you\n\n2\n00:00:03,000 --> 00:00:04,000\nok\n"))
    assert [w["w"] for w in ws] == ["hi", "extraordinary", "you", "ok"]
    assert ws[0]["s"] == 1.0 and abs(ws[2]["e"] - 3.0) < 0.01 and ws[3]["seg"] != ws[0]["seg"]
    assert all(a["s"] <= a["e"] <= b["s"] + 1e-6 for a, b in zip(ws, ws[1:]))
    assert ws[1]["e"] - ws[1]["s"] > ws[0]["e"] - ws[0]["s"]          # long word = more time
    assert all(w["est"] for w in ws)


def test_heard_words_replace_the_estimate():
    ws = srt.words(srt.parse("1\n00:00:00,000 --> 00:00:04,000\ngive me one minute\n"))
    heard = [{"w": "Give", "s": 0.5, "e": 0.7}, {"w": "me", "s": 0.7, "e": 0.9}, {"w": "minute.", "s": 3.0, "e": 3.6}]
    out, share = srt.align(ws, heard)
    assert share == 0.75 and out[0]["s"] == 0.5 and out[3]["s"] == 3.0
    assert 0.9 <= out[2]["s"] <= 3.0                                   # "one" was not heard → between its neighbours
    assert all(a["s"] <= b["s"] for a, b in zip(out, out[1:]))


# ---------------------------------------------------------------- effects: every one draws, at any size

def approved():
    return json.loads((EX / "timeline_starting_over.json").read_text(encoding="utf-8"))["timeline"]


def test_every_effect_type_and_cutaway_variant_draws_a_frame():
    """One rendered frame per effect (the conventions' test frame), from the approved plan + the two rule plans."""
    tls = [approved()]
    for name, dur in (("beispiel_starting_over.srt", 57.2), ("beispiel_anxiety.srt", 66.4)):
        ws = ex_words(name)
        p = planner.plan_rules(ws, dur, [], NO_FB)
        tls.append(planner.timeline(p["rows"], dur, p["hook_end"]))
    ws = ex_words()
    for typ in builders.BUILDERS:                                   # every builder on a real sentence
        tls.append(builders.build(typ, "", ws[14:28], ws[28]["s"], [], {}))
    for v in effects.CUTAWAY_VARIANTS:
        tls.append(builders.build("cutaway", v, ws[158:164], ws[164]["s"], [], {}))
    seen, variants = set(), set()
    for tl in tls:
        r = renderer(tl)
        for it in tl:
            t = min(it["t1"] - 0.08, it["t0"] + 4.0)
            src = grey()
            src[::8] = 90                                          # stripes, so blur and zoom change the picture too
            out = r.frame(src.copy(), int(round(t * 30)))
            assert out.shape == (360, 640, 3) and out.dtype == np.uint8
            if it["type"] != "punch" or it["params"].get("zoom", 1) > 1.01:
                assert np.abs(out.astype(int) - src).sum() > 0, it["type"]
            seen.add(it["type"])
            if it["type"] == "cutaway":
                variants.add(it["params"]["variant"])
    assert seen == set(effects.TYPES), set(effects.TYPES) - seen
    assert variants == set(effects.CUTAWAY_VARIANTS)
    assert set(effects.DESCRIBE) == set(effects.TYPES)


def test_approved_values_scale_from_4k_to_any_size():
    for W, H in ((3840, 2160), (1280, 720), (640, 360), (1080, 1920)):
        ctx = Ctx(W, H, 30.0, 60.0, timer_start=4.0)
        assert abs(ctx.s(950) - 950 * min(W / 3840, H / 2160)) <= 1
        x0, y0, x1, y1 = ctx.timer_box()
        assert x0 > W * 0.6 and y0 > H * 0.7 and x1 <= W and y1 <= H   # the timer sits bottom right
    r = renderer(approved(), 1080, 1920, 57.2)
    assert r.frame(np.full((1920, 1080, 3), 140, np.uint8), 60).shape == (1920, 1080, 3)


def test_giant_word_is_behind_the_person_and_in_front_without_mask_is_counted():
    tl = [{"type": "giant_behind", "t0": 0.0, "t1": 3.0, "params": {"text": "MINUTE", "times": [0.0], "size": 950, "color": "lilac"}}]
    r = renderer(tl)
    out = r.frame(grey(), 45)
    person = out[100:, 245:395]
    assert np.abs(person.astype(int) - (150, 140, 130)).max() <= 2            # she is untouched
    assert (np.abs(out[:, :200].astype(int) - (150, 140, 130)).sum(axis=2) > 60).any()   # the word is there, left of her

    class NoMasks(FakeMasks):
        def get(self, fi, W, H):
            return None
    r2 = renderer(tl, masks=NoMasks())
    r2.frame(grey(), 45)
    assert r2.missing_masks == 1


def test_timer_counts_down_to_zero_at_the_end():
    r = renderer([{"type": "timer", "t0": 4.0, "t1": 57.3, "params": {}}], dur=57.2)
    a, b, c = (r.frame(grey(), fi) for fi in (60, 600, 1715))
    assert np.array_equal(a, grey())                                   # no timer during the hook
    assert not np.array_equal(b, grey()) and not np.array_equal(b, c)


# ---------------------------------------------------------------- layout rules

@pytest.mark.parametrize("face", [(0.42, 0.25, 0.16, 0.28), (0.30, 0.20, 0.18, 0.32), (0.55, 0.30, 0.15, 0.27), (0.44, 0.10, 0.2, 0.36)])
@pytest.mark.parametrize("size", [(1280, 720), (640, 360)])
def test_text_is_never_over_the_face_never_cut_off_and_clear_of_the_timer(face, size):
    W, H = size
    ws = ex_words()
    p = planner.plan_rules(ws, 57.2, [], NO_FB)
    tl = [it for it in planner.timeline(p["rows"], 57.2, p["hook_end"])
          if it["type"] in ("wordpop", "typewriter_low", "stack_tl", "smash", "timer")]
    tl += [it for it in approved() if it["type"] == "wordpop"]
    r = renderer(tl, W, H, 57.2, face)
    checked = 0
    for it in tl:
        if it["type"] == "timer":
            continue
        t = min(it["t1"] - 0.05, 57.1)
        r.ctx.boxes = []
        r.frame(np.full((H, W, 3), 140, np.uint8), int(round(t * 30)))
        fc = effects.face_core(r.ctx, t)
        fc = (fc[0] + 2, fc[1] + 2, fc[2] - 2, fc[3] - 2)             # 2 px measuring tolerance
        tb = r.ctx.timer_box() if t >= 4.2 else None
        if tb:                       # timer_box has a 30 px (at 4K) safety margin around the pill; allow 2/3 of it
            m = 20 * r.ctx.k
            tb = (tb[0] + m, tb[1] + m, tb[2], tb[3])
        for tag, x0, y0, x1, y1 in r.ctx.boxes:
            if tag not in ("text", "wordpop", "typewriter_low", "stack_tl", "smash"):
                continue
            checked += 1
            assert x0 >= -1 and y0 >= -1 and x1 <= W + 1 and y1 <= H + 1, (it["type"], "cut off", (x0, y0, x1, y1))
            assert not effects._hit((x0, y0, x1, y1), fc), (it["type"], "over the face", t)
            if tb:
                assert not effects._hit((x0, y0, x1, y1), tb), (it["type"], "behind the timer", t)
    assert checked > 60


# ---------------------------------------------------------------- planner

@pytest.mark.parametrize("name,dur,topic", [("beispiel_starting_over.srt", 57.2, "STARTING OVER"), ("beispiel_anxiety.srt", 66.4, "ANXIETY")])
def test_rule_planner_makes_a_complete_plan_without_any_ai(name, dur, topic):
    ws = ex_words(name)
    p = planner.plan_rules(ws, dur, [], NO_FB)
    rows = p["rows"]
    assert p["source"] == "rules" and p["topic"] == topic and rows[0]["type"] == "hook"
    assert rows[0]["w0"] == 0 and rows[-1]["w1"] == len(ws) - 1
    assert all(a["w1"] + 1 == b["w0"] for a, b in zip(rows, rows[1:]))            # every word, once
    kinds = [planner.kind(r) for r in rows[1:]]
    assert not any(a == b == c for a, b, c in zip(kinds, kinds[1:], kinds[2:]))   # never 3× the same in a row
    assert kinds.count("typewriter_low") <= 4
    assert 1 <= sum(k == "blur_push" for k in kinds) <= 2
    assert 3 <= sum(k.startswith("cutaway") for k in kinds) <= 6
    assert rows[-1]["type"] == "giant_behind"                                     # closing sentence
    assert all(r["t1"] - r["t0"] >= 1.15 for r in rows)
    assert sum(bool(r["alts"]) for r in rows) >= 5                               # alternatives for the key spots
    tl = planner.timeline(rows, dur, p["hook_end"])
    assert tl and all(set(it) >= {"type", "t0", "t1", "params"} and it["type"] in effects.TYPES for it in tl)
    assert [it for it in tl if it["type"] == "timer"][0]["t0"] == p["hook_end"]
    tab = planner.table(rows)
    assert set(tab[1]) >= {"t0", "spoken", "effect", "text", "why", "alts"} and all(r["text"] for r in tab)
    # only her spoken words appear on screen
    said = {srt.norm(w["w"]) for w in ws} | {"0", "…"}
    for it in tl:
        for tok in builders.on_screen([it]).replace("·", " ").split():
            n = srt.norm(tok)
            assert not n or n in said or n.rstrip("s") in said or n.isdigit() or n in ("years", "year", "sec"), (it["type"], tok)


def test_rules_pick_the_matching_picture():
    ws = ex_words()
    by = {r["spoken"].split()[0] + " " + r["spoken"].split()[1]: r for r in planner.plan_rules(ws, 57.2, [], NO_FB)["rows"]}
    assert planner.kind(by["starting over"]) == "cutaway/book"            # book / chapter metaphor
    assert by["guess what"]["type"] == "stamp"                            # "that voice is lying"
    assert by["ever since"]["type"] == "loading"                          # "you're evolving"
    assert by["I left"]["type"] == "counter"                              # "10 year"
    assert planner.kind(by["I wasn't"]) == "cutaway/flip"                 # reframe
    assert planner.kind(by["saying is"]) == "cutaway/split"               # two sides


def test_without_a_claude_key_the_rules_are_used_and_the_plan_says_so(data, monkeypatch):
    from editor_app import claude
    monkeypatch.setattr(claude, "available", lambda: False)
    monkeypatch.setattr(planner, "RETRY_WAIT", 0)
    p = planner.plan(ex_words(), 57.2)
    assert p["source"] == "rules" and "not by Claude" in p["notes"][0] and "No Claude key" in p["notes"][0]
    assert p["llm"] == {**p["llm"], "asked": False, "ok": False, "code": "no_key", "attempts": 0}
    calls = []
    p = planner.plan(ex_words(), 57.2, ask=lambda prompt: calls.append(1) or (_ for _ in ()).throw(RuntimeError("offline")))
    assert p["source"] == "rules" and "offline" in p["notes"][0] and len(calls) == 2      # one retry, then the rules
    assert p["llm"]["code"] == "other" and "RuntimeError" in p["llm"]["reason"]


# ---------------------------------------------------------------- every way Claude can fail, with a fake Claude

def good_rows(n_words, start=14, cut_at=None):
    rows, a = [], start
    kinds = ["wordpop", "smash", "typewriter_low", "stamp", "scribble", "checklist"]
    while a < (cut_at or n_words):
        b = min(a + 7, n_words - 1)
        rows.append({"w0": a, "w1": b, "type": kinds[len(rows) % len(kinds)], "variant": "", "emphasis": [b],
                     "why": "Because of \"this\" {word}", "alts": [{"type": "smash", "variant": "", "why": "louder"}]})
        a = b + 1
    return rows


def api_error(cls_name, status, kind, message):
    import anthropic
    import httpx2
    resp = httpx2.Response(status, request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"),
                           json={"type": "error", "error": {"type": kind, "message": message}})
    return getattr(anthropic, cls_name)(message, response=resp, body=resp.json())


class FakeClaude:
    """Stands in for the Anthropic client: every call takes the next prepared answer (an error or a message)."""

    def __init__(self, monkeypatch, *answers):
        from types import SimpleNamespace as NS
        from editor_app import claude
        self.answers, self.calls = list(answers), []
        me = self

        def create(**kw):
            me.calls.append(kw)
            a = me.answers.pop(0) if len(me.answers) > 1 else me.answers[0]
            if isinstance(a, Exception):
                raise a
            text, stop = a if isinstance(a, tuple) else (a, "end_turn")
            return NS(stop_reason=stop, model="claude-opus-5-5", content=[NS(type="text", text=text)])
        msgs = NS(create=create)
        client = NS(messages=msgs, beta=NS(messages=msgs))
        client.with_options = lambda **kw: client
        monkeypatch.setattr(claude, "_client", lambda key=None: client)
        monkeypatch.setattr(claude, "available", lambda: True)
        monkeypatch.setattr(claude, "load_key", lambda: "sk-ant-test")
        monkeypatch.setattr(planner, "RETRY_WAIT", 0)
        claude._health.clear()


def test_expired_key_is_said_plainly_and_not_retried(data, monkeypatch, capsys):
    from editor_app import claude
    fake = FakeClaude(monkeypatch, api_error("AuthenticationError", 401, "authentication_error", "invalid x-api-key"))
    p = planner.plan(ex_words(), 57.2)
    assert p["source"] == "rules" and len(fake.calls) == 1                     # a dead key is not asked twice
    assert p["llm"]["code"] == "auth" and p["llm"]["asked"] and not p["llm"]["ok"]
    assert p["llm"]["reason"] == claude.MSG_AUTH and "no longer valid" in p["notes"][0] and "Settings" in p["notes"][0]
    assert "AuthenticationError" in capsys.readouterr().err                    # full error on the server console
    assert claude._health["valid"] is False                                    # Settings knows at once, without a new check


def test_no_credit_is_a_different_message_than_an_expired_key(data, monkeypatch):
    from editor_app import claude
    fake = FakeClaude(monkeypatch, api_error("BadRequestError", 400, "invalid_request_error",
                                             "Your credit balance is too low to access the Anthropic API."))
    p = planner.plan(ex_words(), 57.2)
    assert p["llm"]["code"] == "billing" and p["llm"]["reason"] == claude.MSG_BILLING and len(fake.calls) == 1
    assert "credit" in p["llm"]["reason"] and "no longer valid" not in p["llm"]["reason"]
    FakeClaude(monkeypatch, api_error("APIStatusError", 402, "billing_error", "payment required"))
    assert planner.plan(ex_words(), 57.2)["llm"]["code"] == "billing"


def test_network_trouble_is_retried_once_and_then_named(data, monkeypatch):
    import anthropic
    import httpx2
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    ws = ex_words()
    fake = FakeClaude(monkeypatch, anthropic.APIConnectionError(request=req), json.dumps({"rows": good_rows(len(ws))}))
    p = planner.plan(ws, 57.2)
    assert p["source"] == "claude" and p["llm"]["attempts"] == 2 and p["llm"]["ok"]     # second try worked
    assert fake.calls[0]["output_config"]["effort"] == "medium" and fake.calls[1]["output_config"]["effort"] == "low"
    fake = FakeClaude(monkeypatch, anthropic.APITimeoutError(req))
    p = planner.plan(ws, 57.2)
    assert p["source"] == "rules" and p["llm"]["code"] == "timeout" and "too long" in p["llm"]["reason"] and len(fake.calls) == 2
    fake = FakeClaude(monkeypatch, anthropic.APIConnectionError(request=req))
    p = planner.plan(ws, 57.2)
    assert p["llm"]["code"] == "network" and "internet" in p["llm"]["reason"]
    FakeClaude(monkeypatch, api_error("APIStatusError", 529, "overloaded_error", "Overloaded"))
    assert planner.plan(ws, 57.2)["llm"]["code"] == "overloaded"
    FakeClaude(monkeypatch, api_error("NotFoundError", 404, "not_found_error", "model: claude-opus-5-5"))
    p = planner.plan(ws, 57.2)
    assert p["llm"]["code"] == "model" and "Claude answered with an error" in p["llm"]["reason"]


def test_refusal_and_unreadable_answers(data, monkeypatch, capsys):
    ws = ex_words()
    fake = FakeClaude(monkeypatch, ("", "refusal"))
    p = planner.plan(ws, 57.2)
    assert p["source"] == "rules" and p["llm"]["code"] == "refusal" and len(fake.calls) == 1
    fake = FakeClaude(monkeypatch, "Sorry, here is my plan: first a word pop, then …")
    p = planner.plan(ws, 57.2)
    assert p["source"] == "rules" and p["llm"]["code"] == "unreadable" and len(fake.calls) == 2
    assert "could not be read" in p["notes"][0] and "Sorry, here is my plan" in capsys.readouterr().err
    FakeClaude(monkeypatch, json.dumps({"rows": good_rows(len(ws))[:2]}))
    p = planner.plan(ws, 57.2)
    assert p["source"] == "rules" and p["llm"]["code"] == "too_few" and "usable row" in p["llm"]["reason"]


def test_answers_that_can_be_repaired_are_used(data, monkeypatch):
    ws = ex_words()
    full = json.dumps({"rows": good_rows(len(ws))})
    FakeClaude(monkeypatch, "Here is the plan:\n```json\n" + full + "\n```\nHope it helps!")
    p = planner.plan(ws, 57.2)
    assert p["source"] == "claude" and p["llm"]["ok"] and p["llm"]["attempts"] == 1 and p["notes"] == []
    # cut off in the middle of a row (max_tokens): the complete rows stay Claude's, the rest comes from the rules
    cut = full[: full.index('{"w0": 110')] + '{"w0": 110, "w1": 117, "type": "sma'
    FakeClaude(monkeypatch, (cut, "max_tokens"))
    p = planner.plan(ws, 57.2)
    rows = p["rows"]
    assert p["source"] == "claude" and p["llm"]["code"] == "cut" and p["llm"]["filled"] >= 1 and p["llm"]["attempts"] == 1
    assert "cut off" in p["notes"][0] and "built-in rules" in p["notes"][0]
    assert all(a["w1"] + 1 == b["w0"] for a, b in zip(rows, rows[1:])) and rows[-1]["w1"] == len(ws) - 1
    assert any("built-in rule" in r["why"] for r in rows if r["w0"] >= 110) and not any("built-in rule" in r["why"] for r in rows if r["w1"] < 110)
    data2, was_cut = planner.read_answer({"text": cut, "stop_reason": "max_tokens"})
    assert was_cut and [r["w0"] for r in data2["rows"]] == [r["w0"] for r in good_rows(len(ws)) if r["w0"] < 110]
    assert planner.read_answer("[]") == ({"rows": []}, False) and planner.read_answer("") == (None, False)


def test_the_prompt_fits_and_the_schema_is_strict(data):
    ws = ex_words()
    prompt = planner.build_prompt(ws, builders.find_hook(ws), [], planner.feedback())
    assert 4000 < len(prompt) < 60000                 # two approved plans + rules + words: far below any limit
    def strict(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node.get("additionalProperties") is False and set(node["required"]) == set(node["properties"])
            for v in node.values():
                strict(v)
        elif isinstance(node, list):
            for v in node:
                strict(v)
    strict(planner.SCHEMA)


def test_claude_answer_is_used_and_made_safe(data):
    ws = ex_words()
    seen = {}

    def ask(prompt):
        seen["p"] = prompt
        rows = [{"w0": 14, "w1": 27, "type": "paper_notes", "variant": "", "emphasis": [], "why": "List", "alts": [
                    {"type": "stack_tl", "variant": "", "why": "also a list"}, {"type": "nonsense", "variant": "", "why": "x"}]},
                {"w0": 28, "w1": 46, "type": "explosion", "variant": "", "emphasis": [], "why": "invalid", "alts": []},
                {"w0": 47, "w1": 62, "type": "cutaway", "variant": "wobble", "emphasis": [51], "why": "zero", "alts": []},
                {"w0": 60, "w1": 120, "type": "typewriter_low", "variant": "", "emphasis": [], "why": "overlaps", "alts": []},
                {"w0": 121, "w1": 400, "type": "giant_behind", "variant": "full", "emphasis": [171], "why": "ending", "alts": []}]
        return {"rows": rows}
    p = planner.plan(ws, 57.2, ask=ask)
    rows = p["rows"]
    assert p["source"] == "claude" and rows[0]["type"] == "hook" and p["llm"]["ok"] and p["llm"]["filled"] == 1
    assert "1 row was filled in by the built-in rules" in p["notes"][0]
    assert "[14]you" in seen["p"] and "Approved example: Starting over" in seen["p"] and "Approved example: Anxiety" in seen["p"]
    assert all(a["w1"] + 1 == b["w0"] for a, b in zip(rows, rows[1:])) and rows[-1]["w1"] == len(ws) - 1
    assert all(r["type"] in effects.TYPES or r["type"] == "hook" for r in rows)
    assert rows[1]["alts"] == [{"type": "stack_tl", "variant": "", "why": "also a list"}]
    assert rows[2]["type"] == "wordpop"                                    # the invalid row's words are still shown
    assert planner.kind(rows[3]) == "cutaway/J"                            # unknown variant → default
    assert "WASTING" in rows[-1]["text"]                                   # emphasis → the giant word


def test_examples_for_claude_cover_their_transcripts():
    for name in ("starting_over", "anxiety"):
        e = planner._load_example(name)
        ws = ex_words(f"beispiel_{name}.srt")
        assert e["rows"][-1]["w1"] == len(ws) - 1
        assert all(a["w1"] + 1 == b["w0"] for a, b in zip(e["rows"], e["rows"][1:]))
        assert all(r["type"] in effects.TYPES for r in e["rows"])


def test_feedback_is_remembered_and_used_next_time(data):
    planner.add_feedback({"action": "note", "note": "staying statt saying"})
    planner.add_feedback({"action": "note", "note": "text gone too fast"})
    planner.add_feedback({"action": "note", "note": "zu viele Sounds"})
    for _ in range(2):
        planner.add_feedback({"action": "delete", "from": "stamp", "spoken": "x"})
        planner.add_feedback({"action": "swap", "from": "loading", "to": "smash", "spoken": "y"})
    fb = json.loads((data / "feedback_rules.json").read_text(encoding="utf-8"))
    assert fb["corrections"] == {"saying": "staying"} and len(fb["rules"]) == 7
    lrn = planner.learned()
    assert lrn["avoid"] == ["stamp"] and lrn["prefer"] == {"loading": "smash"} and lrn["extra_hold"] > 0 and lrn["fewer_sounds"]
    p = planner.plan(ex_words(), 57.2)
    assert not any(r["type"] in ("stamp", "loading") for r in p["rows"])
    assert any("staying" in r["spoken"] for r in p["rows"]) and not any("saying" in r["spoken"].split() for r in p["rows"])


def test_history_asks_for_three_new_elements(data):
    ws = ex_words()
    first = planner.plan_rules(ws, 57.2, [], NO_FB)
    planner.add_history("g1", first["topic"], first["rows"])
    hist = json.loads((data / "history.json").read_text(encoding="utf-8"))
    assert hist[0]["sid"] == "g1" and "paper_notes" in hist[0]["effects"]
    again = planner.plan_rules(ws, 57.2, hist, NO_FB)
    new = {planner.kind(r) for r in again["rows"][1:]} - set(hist[0]["effects"])
    assert len(new) >= 3 or any("new compared with your last video" in n or "are new compared" in n for n in again["notes"])
    assert any("did not have" in c for c in planner.check(first["rows"], 57.2, hist))
    assert not any("did not have" in c for c in planner.check(first["rows"], 57.2, []))


def test_checks_flag_broken_mix():
    ws = ex_words()
    rows = planner.plan_rules(ws, 57.2, [], NO_FB)["rows"]
    for r in rows[1:6]:
        r["type"], r["variant"] = "typewriter_low", ""
    out = " ".join(planner.check(rows, 57.2, []))
    assert "three times in a row" in out and "typewriter" in out


# ---------------------------------------------------------------- sound

def test_sounds_only_on_big_moments_and_the_voice_stays():
    tl = approved()
    ev = sound.events(tl, 57.2)
    kinds = [k for _t, k in ev]
    assert 10 <= len(ev) <= 20 and "tick" not in kinds and "swish" not in kinds
    assert kinds.count("boom") == 5 and kinds.count("paper") == 1 and kinds.count("bang") <= 4
    assert len(sound.events(tl, 57.2, fewer=True)) <= 12
    voice = np.zeros((sound.SR * 6, 2), np.float32)
    voice[:, 0] = voice[:, 1] = 0.5 * np.sin(np.arange(sound.SR * 6) * 2 * np.pi * 220 / sound.SR)
    m_only, ev0 = sound.mix(voice, "music", tl, 6.0)
    both, ev1 = sound.mix(voice, "music_sfx", tl, 6.0)
    assert ev0 == [] and len(ev1) >= 1 and m_only.shape == voice.shape and np.abs(both).max() <= 1.0
    music = m_only - np.tanh(voice * 1.05) / np.tanh(1.05)
    assert 0.001 < np.sqrt((music ** 2).mean()) < 0.25 * np.sqrt((voice ** 2).mean())   # clearly under the voice


# ---------------------------------------------------------------- thumbnail and texts

def test_thumbnail_is_1920_wide_under_2_mb_with_the_topic_beside_her(tmp_path):
    photo = Image.new("RGB", (2400, 1600), (200, 190, 180))

    def mask(rgb):
        m = np.zeros(rgb.shape[:2], np.uint8)
        m[300:, 1300:1700] = 255
        return m
    ws = ex_words()
    lines = extras.promise_lines(ws, builders.find_hook(ws))
    assert lines == ["I'LL CHANGE HOW YOU", "FEEL ABOUT"]
    img = extras.thumbnail(photo, "STARTING OVER", lines, mask_fn=mask, face_fn=lambda im: None)
    info = extras.save_thumbnail(img, tmp_path / "t.jpg")
    out = Image.open(tmp_path / "t.jpg")
    assert out.size == (1920, 1080) and info["bytes"] < 2_000_000
    a = np.asarray(out).astype(int)
    lilac = (np.abs(a - (122, 100, 158)).sum(axis=2) < 40)
    assert lilac[500:1000, 60:960].sum() > 20000                       # the giant topic word, left
    assert lilac[:, 1000:].sum() == 0                                  # never on her (she is on the right)


def test_texts_fall_back_to_templates_and_say_so(data):
    t = extras.texts("STARTING OVER", "give me one minute and I will change how you feel about starting over")
    assert t["source"] == "templates" and "not from Claude" in t["warnings"][0]
    assert len(t["hashtags"]) == 5 and all(h.startswith("#") for h in t["hashtags"]) and len(set(t["hashtags"])) == 5
    assert len(t["titles"]) == 5 and t["titles"][0].startswith("Give me 1 minute") and 5 <= len(t["tags"]) <= 15


def test_texts_from_claude_are_cleaned(data):
    t = extras.texts("ANXIETY", "…", ask=lambda p: {
        "titles": ["Give me 1 minute", "This will cure your anxiety"], "hashtags": ["anxiety", "#Mindset", "a b"],
        "description": "A calm start. This heals anxiety guaranteed.\nSmall steps help.", "tags": ["anxiety", "#coach"]})
    assert t["source"] == "claude" and t["titles"] == ["Give me 1 minute"]
    assert t["description"] == "A calm start.\nSmall steps help." and len(t["hashtags"]) == 5
    assert any("healing promise" in w for w in t["warnings"]) and t["tags"] == ["anxiety", "coach"]


# ---------------------------------------------------------------- words on the time line of the cut video

def transcript(text: str, start=0.0, step=0.5, seg_every=None) -> dict:
    """One word every `step` s (0.4 s long). '|' starts a new transcript segment."""
    segs, t = [], start
    for part in text.split("|"):
        words = []
        for w in part.split():
            words.append({"w": w, "s": round(t, 2), "e": round(t + 0.4, 2), "p": 0.9})
            t += step
        segs.append({"s": words[0]["s"], "e": words[-1]["e"], "text": part.strip(), "words": words})
    return {"language": "en", "model": "test", "duration": round(t + 0.5, 2), "segments": segs}


def test_words_move_onto_the_cut_time_line_and_struck_words_are_gone():
    t = transcript("Give me one minute. | And I will, um, change how you feel about fear. | You never stop anyway.")
    #                0    1  2   3        4   5 6     7   8      9   10  11   12    13     14  15    16   17
    flags = [False] * 18
    for k in (7, 14, 15):                                        # "um," struck out; "You never" lies in a time cut
        flags[k] = True
    keep = [(0.0, 3.45), (4.0, 6.95), (8.0, 9.0)]                # two cuts: 0.55 s and 1.05 s taken out
    ws = source.cut_words(t, flags, keep)
    assert [w["w"] for w in ws] == ["give", "me", "one", "minute", "and", "I", "will", "change", "how", "you", "feel",
                                    "about", "fear", "stop", "anyway"]
    at = {w["w"]: w["s"] for w in ws}
    assert at["give"] == 0.0 and at["minute"] == 1.5 and at["will"] == 3.0       # before the first cut: unchanged
    assert at["change"] == pytest.approx(4.0 - 0.55) and at["fear"] == pytest.approx(6.5 - 0.55)
    assert at["stop"] == pytest.approx(8.0 - 0.55 - 1.05) and at["anyway"] == pytest.approx(8.5 - 1.6)
    assert all(a["s"] < b["s"] and a["e"] > a["s"] for a, b in zip(ws, ws[1:]))
    assert ws[-1]["e"] <= 7.4 + 1e-6                             # nothing after the end of the cut video
    assert not any(c in w["w"] for w in ws for c in ".,!?")      # no sentence punctuation on screen
    segs = [w["seg"] for w in ws]
    assert segs[3] != segs[4] and segs[12] != segs[13] and segs == sorted(segs)   # one piece of text per sentence
    assert ws[4]["w"] == "and" and ws[5]["w"] == "I"             # sentence start lower case, "I" stays


def test_words_fully_inside_a_removed_stretch_are_dropped_and_no_cut_changes_nothing():
    t = transcript("one two three four five six")
    same = source.cut_words(t, [False] * 6, [(0.0, 3.5)])
    assert [(w["w"], w["s"]) for w in same] == [("one", 0.0), ("two", 0.5), ("three", 1.0), ("four", 1.5), ("five", 2.0), ("six", 2.5)]
    ws = source.cut_words(t, [False] * 6, [(0.0, 0.9), (2.0, 3.5)])   # "three" and "four" are in the hole
    assert [w["w"] for w in ws] == ["one", "two", "five", "six"]
    assert ws[2]["s"] == 0.9 and ws[3]["s"] == 1.4
    assert source.clean("“Hello,”", False) == "Hello" and source.clean("I'm", True) == "I'm" and source.clean("NASA.", True) == "NASA"


def test_long_sentences_are_split_into_short_pieces():
    t = transcript("this is a very long sentence without any stop that just keeps going and going on, and then it has a comma and more words")
    ws = source.cut_words(t, [False] * 25, [(0.0, 20.0)])
    sizes = [sum(1 for w in ws if w["seg"] == k) for k in range(ws[-1]["seg"] + 1)]
    assert max(sizes) <= source.MAX_SEG_WORDS and len(sizes) >= 3


def test_the_hook_sentence_is_not_torn_apart_after_ten_words():
    # speech recognition gives the hook as ONE sentence of 14 words; the topic must stay "STARTING OVER"
    t = transcript("Give me one minute and I will change how you feel about starting over. You quit the job.")
    ws = source.cut_words(t, [False] * 18, [(0.0, 20.0)])
    first = [w["w"] for w in ws if w["seg"] == 0]
    second = [w["w"] for w in ws if w["seg"] == 1]
    assert first == ["give", "me", "one", "minute"] and second[0] == "and" and second[-2:] == ["starting", "over"]
    p = planner.plan(ws, 20.0, use_llm=False)
    assert p["topic"] == "STARTING OVER" and p["rows"][0]["type"] == "hook"


# ---------------------------------------------------------------- inside a project: plan → stills → her OK → render

def make_video(path: Path, seconds=3, size="320x180"):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}:d={seconds}:r=30",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-shortest", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                    "-color_range", "tv", "-crf", "12", "-c:a", "aac", str(path)], check=True)


TEXT = "Give me one minute | and I will change how you feel about fear. | You never stop anyway. | So here is the simple fix today."


PREVIEW_ASKED: list = []


def project(data, monkeypatch, seconds=12) -> str:
    """A finished project (video + transcript), made directly on disk – no upload, no speech recognition."""
    from editor_app import cutstore, projects
    pid = "20261215-120000-abc123"
    d = projects.path(pid)
    d.mkdir(parents=True)
    make_video(d / "original.mp4", seconds)
    info = media.probe(d / "original.mp4")
    projects.save({"id": pid, "name": "My video", "mode": "youtube", "created": 0, "original_name": "my video.mp4",
                   "original_file": "original.mp4", "size": 1, "uploaded": 1, "status": "fertig", "step": "", "progress": 1.0,
                   "message": "", "error": None, "info": info, "settings": {"model": "auto", "language": "en"},
                   "transcript": None, "manual_cut": True})
    t = transcript(TEXT, start=0.5, step=0.5)
    t["duration"] = float(seconds)
    (d / "transkript.json").write_text(json.dumps(t), encoding="utf-8")
    cutstore.create(pid, t)
    monkeypatch.setattr(analysis, "analyse", lambda video, info, progress=None: {
        "version": analysis.VERSION, "w": 320, "h": 180, "faces": [[0, 130, 40, 60, 60], [12, 130, 40, 60, 60]],
        "face_source": "test", "dark": [[255]], "warnings": []})
    monkeypatch.setattr(store.masks, "MaskStore", lambda *a, **k: FakeMasks())
    monkeypatch.setattr(store, "_set_job", lambda *a, **k: None)
    PREVIEW_ASKED.clear()                                 # no background thread in tests: only note what was asked
    monkeypatch.setattr(store.preview, "request", lambda sid, focus=None: PREVIEW_ASKED.append(focus))
    monkeypatch.setattr(store.extras, "thumbnail", lambda photo, topic, lines, **k: Image.new("RGB", (3840, 2160), (90, 80, 70)))
    return pid


def test_project_rules(data, monkeypatch):
    with pytest.raises(UserError):
        store.view("20261215-120000-nope00")                         # unknown project
    pid = project(data, monkeypatch)
    v = store.view(pid)
    assert v["plan"] is None and not v["stale"] and v["source"]["ready"] and v["source"]["cuts"] == 0
    assert v["combined"] and any("Subtitles" in x for x in v["not_combined"])
    for kind in ("stills", "render", "extras"):
        with pytest.raises(UserError):
            store.enqueue(pid, kind)                                 # no plan yet
    with pytest.raises(UserError):
        store.file(pid, "state.json")
    from editor_app import projects
    projects.update(pid, status="arbeitet")
    assert not store.view(pid)["source"]["ready"]
    with pytest.raises(UserError, match="still being processed"):
        store.enqueue(pid, "plan")


def test_plan_uses_the_cut_video_and_goes_stale_when_the_cuts_change(data, monkeypatch):
    from editor_app import cutstore, projects
    pid = project(data, monkeypatch)
    original = (projects.path(pid) / "original.mp4").read_bytes()
    cutstore.set_time_cuts(pid, [[5.0, 7.0]])                        # one cut of 2 s in the middle
    cutstore.set_words(pid, [14], True)                              # "never" struck out
    v = store.view(pid)
    dur = v["source"]["duration"]
    assert v["source"]["cuts"] == 2 and dur < 10.0                   # the time cut + the struck word
    assert v["source"]["original_duration"] == pytest.approx(12.0, abs=0.05)

    store.make_plan(pid)
    st = store.load(pid)
    cut = store.pdir(pid) / "schnitt.mp4"
    ci = media.probe(cut)
    assert abs(ci["duration"] - dur) < 0.1 and (ci["width"], ci["height"]) == (320, 180) and ci["has_audio"]
    assert st["video"]["file"] == "schnitt.mp4" and st["words_source"] == "transcript"
    words = [w["w"] for w in st["words"]]
    assert "never" not in words and words[:4] == ["give", "me", "one", "minute"]
    src_t = {w["w"]: w["s"] for seg in json.loads((projects.path(pid) / "transkript.json").read_text())["segments"] for w in seg["words"]}
    got = {w["w"]: w["s"] for w in st["words"]}
    from editor_app import subtitles
    tmap = subtitles.TimeMap(source.state(pid)["keep"])
    lead = src_t["Give"] - got["give"]                                # silence before the first word may be trimmed
    assert "fear" not in got and "feel" not in got                    # spoken inside the removed 5–7 s
    assert abs(got["change"] - (src_t["change"] - lead)) < 0.05       # before the cuts: only the trimmed start
    assert got["simple"] == pytest.approx(tmap.clamp(src_t["simple"]), abs=0.03)
    assert src_t["simple"] - got["simple"] - lead >= 2.0 + 0.3        # after: the 2 s cut and the struck word are gone
    assert st["plan"]["rows"][0]["type"] == "hook" and st["plan"]["rows"][-1]["t1"] <= ci["duration"] + 0.1
    assert not any("never" in r["spoken"].split() for r in st["plan"]["rows"])
    v = store.view(pid)
    assert not v["stale"] and v["based_on"]["cuts"] == 2 and v["plan"]["source"] == "rules"
    mtime = cut.stat().st_mtime_ns

    # --- one more struck word: the plan is stale
    cutstore.set_words(pid, [16], True)                              # "anyway."
    assert store.view(pid)["stale"]
    rid = store.view(pid)["plan"]["rows"][1]["id"]
    for call in (lambda: store.enqueue(pid, "stills"), lambda: store.make_stills(pid), lambda: store.approve(pid),
                 lambda: store.edit_row(pid, rid, "accept"), lambda: store.render_final(pid)):
        with pytest.raises(UserError):
            call()
    cutstore.set_words(pid, [16], False)                             # taken back → the plan fits again
    assert not store.view(pid)["stale"]

    # --- another cut: stale, a new plan re-renders the cut video
    cutstore.set_time_cuts(pid, [[5.0, 7.0], [9.0, 10.0]])
    assert store.view(pid)["stale"]
    with pytest.raises(UserError, match="cut of this video has changed"):
        store.make_stills(pid)
    store.make_plan(pid)
    v = store.view(pid)
    assert not v["stale"] and v["based_on"]["cuts"] == 3 and v["stills"] is None and not v["approved"]
    assert cut.stat().st_mtime_ns != mtime and abs(media.probe(cut)["duration"] - v["source"]["duration"]) < 0.1
    assert v["source"]["duration"] < dur - 0.5
    store.make_plan(pid)                                             # same cut again → the cache file is reused
    m2 = cut.stat().st_mtime_ns
    store.make_plan(pid)
    assert cut.stat().st_mtime_ns == m2
    assert (projects.path(pid) / "original.mp4").read_bytes() == original


def test_render_only_after_her_approval_of_the_current_plan(data, monkeypatch):
    from editor_app import cutstore, projects
    pid = project(data, monkeypatch)
    sid = pid
    cutstore.set_time_cuts(pid, [[10.0, 12.0]])
    original = (projects.path(pid) / "original.mp4").read_bytes()
    store.make_plan(sid)
    v = store.view(sid)
    dur = v["source"]["duration"]
    assert v["plan"]["source"] == "rules" and v["plan"]["rows"][0]["type"] == "hook" and v["plan"]["menu"] and not v["claude"]
    with pytest.raises(UserError, match="after your OK"):
        store.enqueue(sid, "render")
    with pytest.raises(UserError, match="preview on the left is complete"):
        store.approve(sid)
    with pytest.raises(UserError, match="after your OK"):
        store.render_final(sid)                                      # also refused below the API

    store.make_stills(sid)
    st = store.load(sid)
    tile = Image.open(store.file(sid, st["stills"]["tile"]))
    assert tile.width == 4 * 640 and len(st["stills"]["frames"]) >= 2 and not st["approved"]
    assert store.approve(sid)["approved"]

    rid = store.view(sid)["plan"]["rows"][1]["id"]
    with pytest.raises(UserError):
        store.edit_row(sid, store.view(sid)["plan"]["rows"][0]["id"], "delete")   # the hook stays
    with pytest.raises(UserError):
        store.edit_row(sid, rid, "swap", "nonsense")
    st = store.edit_row(sid, rid, "swap", "typewriter_low")          # a change takes the approval (and stills) away
    assert not st["approved"] and st["stills"] is None
    row = store.view(sid)["plan"]["rows"][1]
    assert row["type"] == "typewriter_low" and row["status"] == "accepted" and row["alts"]
    st = store.edit_row(sid, rid, "delete", note="too much")
    assert not any(it.get("row") == rid for it in planner.timeline(st["plan"]["rows"], 10.0, None))
    store.edit_row(sid, rid, "restore")
    fb = planner.feedback()["rules"]
    assert [(f["action"], f.get("to", "")) for f in fb] == [("swap", "typewriter_low"), ("delete", "")]
    store.accept_all(sid)
    assert all(r["status"] == "accepted" for r in store.view(sid)["plan"]["rows"])
    with pytest.raises(UserError):
        store.set_sound(sid, "loud")

    store.set_sound(sid, "music_sfx")
    store.make_stills(sid)
    store.approve(sid)
    store.render_final(sid)
    v = store.view(sid)
    res = v["result"]
    assert all(c["ok"] for c in res["checks"]), res["checks"]
    out = media.probe(store.file(sid, res["video"]))
    assert abs(out["duration"] - dur) < 0.1 and (out["width"], out["height"]) == (320, 180) and out["has_audio"]
    mixed = media.probe(store.file(sid, res["sound"]["file"]))
    assert abs(mixed["duration"] - dur) < 0.15 and mixed["has_audio"] and res["sound"]["mode"] == "music_sfx"
    assert (projects.path(pid) / "original.mp4").read_bytes() == original     # her upload was not touched
    assert len(v["extras"]["hashtags"]) == 5 and Image.open(store.file(sid, "thumbnail.jpg")).size == (1920, 1080)
    assert json.loads((data / "history.json").read_text(encoding="utf-8"))[0]["sid"] == sid
    # the project's own cut list and effects are untouched by this mode
    assert cutstore.view(pid)["cutlist"]["time_cuts"] == [[10.0, 12.0]]


def test_render_keeps_length_sound_and_colours(tmp_path):
    """No colour grading: a frame without any effect comes out like it went in (only the video encoding differs)."""
    src, out = tmp_path / "in.mp4", tmp_path / "out.mp4"
    make_video(src, 2)
    info = media.probe(src)
    r = render.Renderer([{"type": "timer", "t0": 1.0, "t1": 2.1, "params": {}}], info["width"], info["height"], info["fps"],
                        info["duration"], None, None, None)
    res = render.render(src, out, info, r)
    o = media.probe(out)
    assert res["frames"] == 60 and abs(o["duration"] - info["duration"]) < 0.05 and o["has_audio"]
    a = analysis.frame_at(src, 0.5, 320, 180).astype(int)
    b = analysis.frame_at(out, 0.5, 320, 180).astype(int)
    assert np.abs(a - b).mean() < 4.0 and abs(a.mean() - b.mean()) < 1.0
    assert not out.with_name("out.part.mp4").exists()
    assert render.bitrate(3840, 2160) == 11_500_000 and render.bitrate(1920, 1080) == 8_000_000


def test_api_routes(data, monkeypatch):
    from fastapi.testclient import TestClient

    from editor_app import main
    pid = project(data, monkeypatch)
    c = TestClient(main.app)
    v = c.get(f"/api/projects/{pid}/gm1").json()
    assert v["plan"] is None and v["source"]["ready"] and v["stale"] is False
    assert c.post(f"/api/projects/{pid}/gm1/job/render").status_code >= 400    # no plan, no approval
    assert c.post(f"/api/projects/{pid}/gm1/job/hack").status_code >= 400
    assert c.put(f"/api/projects/{pid}/gm1/sound", json={"mode": "music"}).json()["sound"] == "music"
    assert c.get(f"/api/projects/{pid}/gm1/file/state.json").status_code >= 400
    assert c.get("/api/projects/20261215-120000-nope00/gm1").status_code >= 400
    assert c.get("/api/gm1").status_code in (404, 405)                         # the stand-alone mode is gone


def test_a_claude_plan_that_cannot_be_drawn_falls_back_with_the_reason(data, monkeypatch):
    ws = ex_words()
    FakeClaude(monkeypatch, json.dumps({"rows": good_rows(len(ws))}))
    real = planner.finish
    n = []
    monkeypatch.setattr(planner, "finish", lambda *a, **k: real(*a, **k) if n else (n.append(1), (_ for _ in ()).throw(TypeError("boom")))[1])
    p = planner.plan(ws, 57.2)
    assert p["source"] == "rules" and p["llm"]["code"] == "build" and "boom" in p["notes"][0]
    monkeypatch.setattr(planner, "finish", real)
    # the row that used to crash the builders: emphasis on the last word of a word-pop row
    rows = good_rows(len(ws))
    rows[0].update(type="wordpop", variant="right", emphasis=[rows[0]["w1"]])
    FakeClaude(monkeypatch, json.dumps({"rows": rows}))
    assert planner.plan(ws, 57.2)["source"] == "claude"


# ---------------------------------------------------------------- live preview: windows, keys, what is redone

def tl_item(typ, t0, t1, **params):
    return {"type": typ, "t0": t0, "t1": t1, "params": params}


def test_preview_windows_cover_every_frame_once():
    from editor_app.give_minute import preview
    wins = preview.windows(54.233, 30.0)
    assert wins[0] == (0, 120) and len(wins) == 14 and sum(n for _f, n in wins) == 1627
    assert all(a[0] + a[1] == b[0] for a, b in zip(wins, wins[1:]))
    assert preview.windows(0.5, 30.0) == [(0, 15)]
    assert preview.size({"width": 3840, "height": 2160}) == (960, 540) and preview.size({"width": 320, "height": 180}) == (320, 180)


def test_changing_one_row_redoes_only_its_windows_and_a_new_cut_redoes_all():
    from editor_app.give_minute import preview
    tl = [tl_item("wordpop", 0.5, 3.0, text="a"), tl_item("smash", 5.0, 6.5, text="b"), tl_item("cutaway", 9.0, 11.5, variant="J"),
          tl_item("giant_behind", 13.0, 15.0, text="C"), tl_item("timer", 4.0, 20.05)]
    base = preview.base_sig("cut-1", {"width": 1280, "height": 720, "fps": 30.0})
    k0 = preview.keys(tl, base, 20.0, 30.0)
    assert len(k0) == 5 and len(set(k0)) == 5 and k0 == preview.keys(json.loads(json.dumps(tl)), base, 20.0, 30.0)   # stable
    changed = lambda k1: [i for i, (a, b) in enumerate(zip(k0, k1)) if a != b]       # noqa: E731

    swap = json.loads(json.dumps(tl)); swap[1] = tl_item("stamp", 5.0, 6.5, text="b")
    assert changed(preview.keys(swap, base, 20.0, 30.0)) == [1]                       # 5.0–6.5 s lies in window 1 (4–8 s)
    delete = [it for it in tl if it["type"] != "cutaway"]
    assert changed(preview.keys(delete, base, 20.0, 30.0)) == [2]                     # 9–11.5 s: window 2 only
    longer = json.loads(json.dumps(tl)); longer[1]["t1"] = 8.6                        # now reaches into the next window
    assert changed(preview.keys(longer, base, 20.0, 30.0)) == [1, 2]
    text = json.loads(json.dumps(tl)); text[3]["params"]["text"] = "D"
    assert changed(preview.keys(text, base, 20.0, 30.0)) == [3]
    accept_only = json.loads(json.dumps(tl))                                          # accepting a row changes no picture
    assert changed(preview.keys(accept_only, base, 20.0, 30.0)) == []
    # a punch-in under a text changes how the text is placed, also in the window where the punch is not visible itself
    punch = tl + [tl_item("punch", 2.5, 3.9, zoom=1.2)]
    spans = tl + [tl_item("stack_tl", 3.5, 4.5, lines=["x"])]
    both = spans + [tl_item("punch", 2.5, 3.9, zoom=1.2)]
    assert changed(preview.keys(punch, base, 20.0, 30.0)) == [0]
    assert 1 in changed(preview.keys(both, base, 20.0, 30.0)) and 1 in [i for i, (a, b) in enumerate(zip(preview.keys(spans, base, 20.0, 30.0), preview.keys(both, base, 20.0, 30.0))) if a != b]

    other_cut = preview.base_sig("cut-2", {"width": 1280, "height": 720, "fps": 30.0})
    assert changed(preview.keys(tl, other_cut, 20.0, 30.0)) == [0, 1, 2, 3, 4]         # new cut: everything
    other_size = preview.base_sig("cut-1", {"width": 640, "height": 360, "fps": 30.0})
    assert other_size != base


def test_preview_masks_every_third_frame_and_never_a_hole():
    from editor_app.give_minute import preview
    need = list(range(31, 75))
    pick = preview.mask_subset(need, lambda f: False)
    assert len(pick) <= len(need) // 3 + 2
    assert all(any((f + d) in pick for d in (0, 1, -1, 2, -2)) for f in need)          # MaskStore.get looks ±2 frames
    assert preview.mask_subset(need, lambda f: True) == []                              # all cached (e.g. by the final render)
    assert preview.mask_subset([7], lambda f: False) == [7]


def test_quick_windows_first_but_her_playhead_before_everything():
    from editor_app.give_minute import preview
    wins = preview.windows(20.0, 30.0)
    slow = lambda a, b: 1 if 4.0 <= a < 8.0 else 0                                      # noqa: E731 – window 1 needs masks
    assert preview.pick([0, 1, 2, 3], wins, 30.0, None, slow) == 0
    assert preview.pick([1, 2, 3], wins, 30.0, None, slow) == 2                         # the slow one waits
    assert preview.pick([1, 2, 3], wins, 30.0, 5.0, slow) == 1                          # unless she is looking at it
    assert preview.pick([3, 4], wins, 30.0, 5.0, slow) == 3 and preview.pick([1], wins, 30.0, None, slow) == 1


def test_live_preview_of_a_project_plan_edit_and_cut(data, monkeypatch):
    from editor_app import cutstore, projects
    from editor_app.give_minute import preview
    pid = project(data, monkeypatch)
    original = (projects.path(pid) / "original.mp4").read_bytes()
    assert store.view(pid)["preview"] is None                                           # no plan → nothing to preview
    store.make_plan(pid)
    assert PREVIEW_ASKED == [None]                                                      # a new plan starts the preview
    v = store.view(pid)
    pv = v["preview"]
    dur = v["source"]["duration"]
    assert pv["file"] is None and pv["done"] == 0 and pv["total"] == len(pv["windows"]) >= 3 and not pv["complete"]
    assert pv["windows"][0]["t0"] == 0 and abs(pv["windows"][-1]["t1"] - dur) < 0.05 and (pv["width"], pv["height"]) == (320, 180)
    # row → where the player jumps and which moment shows the row
    for r in v["plan"]["rows"]:
        assert 0 <= r["t0"] < r["t1"] <= dur + 0.01 and r["t0"] <= r["still_t"] <= r["t1"]
    assert [r["t0"] for r in v["plan"]["rows"]] == sorted(r["t0"] for r in v["plan"]["rows"])

    res = preview.update(pid, wait_for_jobs=False)
    pv = store.view(pid)["preview"]
    d = preview.folder(pid)
    assert res["rendered"] == pv["total"] and pv["complete"] and pv["done"] == pv["total"] and all(w["shown"] for w in pv["windows"])
    info = media.probe(d / pv["file"])
    assert abs(info["duration"] - dur) < 0.1 and info["has_audio"] and (info["width"], info["height"]) == (320, 180)
    assert store.approve(pid)["approved"]                                               # her OK is possible without stills now
    assert preview.update(pid, wait_for_jobs=False)["rendered"] == 0                    # nothing to do twice
    first_file = pv["file"]

    # swap one row: only its windows are redone; before that the UI is told which parts are outdated
    row = next(r for r in store.view(pid)["plan"]["rows"] if r["type"] != "hook")
    st = store.edit_row(pid, row["id"], "swap", "typewriter_low" if row["type"] != "typewriter_low" else "smash")
    assert not st["approved"] and PREVIEW_ASKED[-1] == pytest.approx(row["t0"], abs=0.5)
    pv = store.view(pid)["preview"]
    old = [i for i, w in enumerate(pv["windows"]) if not w["shown"]]
    hit = [i for i, w in enumerate(pv["windows"]) if w["t0"] < row["t1"] and w["t1"] > row["t0"]]
    assert old and set(hit) <= set(old) and len(old) < pv["total"] and not pv["complete"] and pv["file"] == first_file
    with pytest.raises(UserError, match="preview on the left is complete"):
        store.approve(pid)
    still = preview.still(pid, row["t0"] + 0.4)                                         # one picture at once
    assert Image.open(still).size == (320, 180) and preview.still(pid, row["t0"] + 0.4) == still
    res = preview.update(pid, wait_for_jobs=False)
    pv = store.view(pid)["preview"]
    assert res["rendered"] == len(old) and pv["complete"] and pv["file"] != first_file

    # accepting changes no picture; deleting does
    acc = next(r for r in store.view(pid)["plan"]["rows"] if r["status"] == "proposed")
    n = len(PREVIEW_ASKED)
    store.edit_row(pid, acc["id"], "accept")
    assert len(PREVIEW_ASKED) == n and store.view(pid)["preview"]["complete"]
    store.edit_row(pid, row["id"], "delete")
    pv = store.view(pid)["preview"]
    assert not pv["complete"] and 0 < sum(1 for w in pv["windows"] if not w["shown"]) < pv["total"]
    store.edit_row(pid, row["id"], "restore")                                           # back again: the old pieces are still there
    assert store.view(pid)["preview"]["done"] == pv["total"]
    assert preview.update(pid, wait_for_jobs=False)["rendered"] == 0 and store.view(pid)["preview"]["complete"]

    # a new cut: no preview while the plan is stale, and after the new plan every window is redone
    cutstore.set_time_cuts(pid, [[9.0, 10.0]])
    v = store.view(pid)
    assert v["stale"] and v["preview"] is None
    with pytest.raises(UserError):
        preview.still(pid, 1.0)
    store.make_plan(pid)
    pv = store.view(pid)["preview"]
    assert pv["done"] == 0 and pv["file"] is None
    res = preview.update(pid, wait_for_jobs=False)
    assert res["rendered"] == pv["total"] and store.view(pid)["preview"]["complete"]
    assert not list(d.glob("p_*" + "nothing")) and len(list(d.glob("pv_*.mp4"))) <= 2    # old joined files are cleaned
    assert (projects.path(pid) / "original.mp4").read_bytes() == original


def test_preview_routes(data, monkeypatch):
    from fastapi.testclient import TestClient
    from editor_app.give_minute import preview
    from editor_app.main import app
    pid = project(data, monkeypatch)
    store.make_plan(pid)
    preview.update(pid, wait_for_jobs=False)
    c = TestClient(app)
    v = c.get(f"/api/projects/{pid}/gm1").json()
    assert v["preview"]["complete"] and v["plan"]["rows"][0]["still_t"] > 0
    r = c.get(f"/api/projects/{pid}/gm1/preview/{v['preview']['file']}")
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4" and len(r.content) > 1000
    assert c.get(f"/api/projects/{pid}/gm1/preview/..%2Fstate.json").status_code >= 400
    assert c.get(f"/api/projects/{pid}/gm1/preview/pv_99999.mp4").status_code >= 400
    r = c.get(f"/api/projects/{pid}/gm1/frame?t=1.0")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    r = c.post(f"/api/projects/{pid}/gm1/preview", json={"focus": 3.0})
    assert r.status_code == 200 and PREVIEW_ASKED[-1] == 3.0


# ---------------------------------------------------------------- start / stop of a row, word-accurate

def test_rows_start_when_their_first_word_is_spoken_and_show_only_their_own_words(data):
    ws = ex_words()
    p = planner.plan(ws, 57.2, use_llm=False)
    for a, b in zip(p["rows"], p["rows"][1:]):
        assert b["t0"] == round(ws[b["w0"]]["s"], 2)                    # starts with its first word
        assert a["t1"] == b["t0"]                                        # stays until the next row starts
    assert all(r["flags"] == [] for r in p["rows"])                      # nothing from another sentence, nothing early
    for r in p["rows"][1:]:
        said = [w["w"].lower() for w in ws[r["w0"]:r["w1"] + 1]]
        parts = builders.screen_parts(r["items"])
        assert parts == sorted(parts, key=lambda x: x["t"]) and all(r["t0"] - 0.06 <= x["t"] <= r["t1"] for x in parts)
        for x in parts:                                                  # each text pops when its first word is said
            first = planner._tok(x["text"])[0]
            if first.isdigit():
                continue
            times = [w["s"] for w in ws[r["w0"]:r["w1"] + 1] if planner._same(planner._tok(w["w"])[0], first)]
            assert times and min(abs(x["t"] - t) for t in times) <= 1.5, (r["spoken"], x)
        assert said


def test_the_table_shows_the_words_in_spoken_order_and_marks_the_giant_one(data):
    ws = [{"w": w, "s": 5.0 + i * 0.35, "e": 5.3 + i * 0.35, "seg": 0, "est": False}
          for i, w in enumerate("the strong one the one who never says no".split())]
    items = builders.build("giant_behind", "full", ws, 9.0, [1, 2], {})
    parts = builders.screen_parts(items)
    assert [x["t"] for x in parts] == sorted(x["t"] for x in parts)
    big = [x["text"] for x in parts if x["big"]]
    assert " ".join(big) == "STRONG ONE"                                 # the giant words, marked
    text = builders.on_screen(items)
    assert text.index("STRONG") < text.index("who") < text.index("never") < text.index("no")
    low = text.lower().replace(" · ", " ")
    assert low.count("one") == 2                                         # the second "one" is not swallowed any more
    row = planner.table(planner.finish([planner._row(ws, 0, 8, "giant_behind", "full", "w", em=[1, 2])], ws, 10.0, None))[0]
    assert [x["text"] for x in row["screen"] if x["big"]] == big


def test_a_plan_whose_times_are_off_is_flagged_and_put_back_on_the_words(data):
    ws = ex_words()
    p = planner.plan(ws, 57.2, use_llm=False)
    good = json.loads(json.dumps(p["rows"]))
    # 1. a row drifted 3 s late (e.g. times from another timeline)
    late = p["rows"][3]
    late["t0"] += 3.0
    def shift(v, d):
        if isinstance(v, dict):
            for k in list(v):
                if k == "t" and isinstance(v[k], (int, float)):
                    v[k] += d
                elif k == "times":
                    v[k] = [x + d for x in v[k]]
                else:
                    shift(v[k], d)
        elif isinstance(v, list):
            for x in v:
                shift(x, d)
    for it in late["items"]:
        it["t0"] += 3.0; it["t1"] += 3.0
        shift(it["params"], 3.0)
    # 2. a row that shows the words of another sentence
    wrong = p["rows"][6]
    for it in wrong["items"]:
        def swap_text(v):
            if isinstance(v, dict):
                for k in list(v):
                    if k == "text" and isinstance(v[k], str) and v[k].strip():
                        v[k] = "burnout"
                    else:
                        swap_text(v[k])
            elif isinstance(v, list):
                for x in v:
                    swap_text(x)
        swap_text(it["params"])
    # 3. a row that pops up half a second before it is said
    early = p["rows"][9]
    for it in early["items"]:
        it["t0"] -= 0.6
        shift(it["params"], -0.6)
    flags = planner.verify(p["rows"], ws, 57.2)
    assert any("long after" in f for f in flags[3]) and any("not spoken in this sentence: burnout" in f for f in flags[6])
    assert any("before it is spoken" in f for f in flags[9]) and any("outside its start" in f for f in flags[9])
    assert all(f == [] for i, f in enumerate(flags) if i not in (2, 3, 6, 9)), flags
    fixed = planner.reanchor(p, ws, 57.2)
    assert set(fixed) == {good[3]["id"], good[6]["id"], good[9]["id"]}
    assert [(r["t0"], r["t1"], r["items"]) for r in p["rows"]] == [(r["t0"], r["t1"], r["items"]) for r in good]
    assert all(r["flags"] == [] for r in p["rows"])


def test_her_own_start_and_stop_move_the_words_with_the_row_and_snap_brings_them_back(data, monkeypatch):
    from editor_app.give_minute import preview
    pid = project(data, monkeypatch)
    store.make_plan(pid)
    preview.update(pid, wait_for_jobs=False)
    v = store.view(pid)
    rows = v["plan"]["rows"]
    i = len(rows) - 2                                                       # a late row: the start of the video stays
    r, nxt = rows[i], rows[i + 1]
    assert r["type"] != "hook" and r["t0"] == r["spoken_t0"] and not r["moved"] and not r["end_set"] and r["flags"] == [] and r["screen"]
    with pytest.raises(UserError):
        store.edit_time(pid, "nope", start=1.0)

    before = {x["text"]: x["t"] for x in r["screen"]}
    store.edit_time(pid, r["id"], start=r["t0"] + 0.5)                     # half a second later
    v2 = store.view(pid)
    r2 = v2["plan"]["rows"][i]
    assert r2["t0"] == pytest.approx(r["t0"] + 0.5, abs=0.011) and r2["moved"] and r2["spoken_t0"] == r["spoken_t0"]
    assert all(x["t"] == pytest.approx(before[x["text"]] + 0.5, abs=0.02) for x in r2["screen"])   # same rhythm
    # it stays until the next row starts, but never loses its own last words
    assert r2["t1"] == pytest.approx(max(nxt["t0"], r["spoken_t1"] + 0.5 + 0.3), abs=0.011) and any("Moved by you" in f for f in r2["flags"])
    assert not any("outside its start" in f for f in r2["flags"])
    assert v2["plan"]["rows"][i - 1]["t1"] == r2["t0"] if i > 1 else True   # the row before stays until this one starts
    assert not v2["approved"] and PREVIEW_ASKED[-1] == pytest.approx(r2["t0"], abs=0.02)
    pv = v2["preview"]
    old = [k for k, w in enumerate(pv["windows"]) if not w["shown"]]
    assert old and not pv["complete"]              # its parts are marked as old (which parts: see the key tests above)

    store.edit_time(pid, r["id"], end=r2["t0"] + 1.0)                      # her own stop
    r3 = store.view(pid)["plan"]["rows"][i]
    assert r3["t1"] == pytest.approx(r2["t0"] + 1.0, abs=0.011) and r3["end_set"] and r3["t0"] == r2["t0"]
    store.edit_time(pid, r["id"], end=nxt["t0"] + 0.8)                     # longer than the rule: overlap is said
    r4 = store.view(pid)["plan"]["rows"][i]
    assert r4["t1"] > nxt["t0"] and (any("Still visible when the next row starts" in f for f in r4["flags"]) or "cutaway" in (r4["type"], nxt["type"]))
    store.edit_time(pid, r["id"], end=0.0)                                 # nonsense is clamped, never negative length
    assert store.view(pid)["plan"]["rows"][i]["t1"] >= r2["t0"] + 0.3

    store.edit_time(pid, r["id"], snap=True)                               # back on the spoken words
    back = store.view(pid)["plan"]["rows"][i]
    assert (back["t0"], back["t1"], back["moved"], back["end_set"], back["flags"]) == (r["t0"], r["t1"], False, False, [])
    assert {x["text"]: x["t"] for x in back["screen"]} == before
    assert preview.update(pid, wait_for_jobs=False)["rendered"] == 0 and store.view(pid)["preview"]["complete"]   # old pieces reused

    cutstore_stale = __import__("editor_app.cutstore", fromlist=["x"])
    cutstore_stale.set_time_cuts(pid, [[9.0, 10.0]])
    with pytest.raises(UserError, match="cut of this video has changed"):
        store.edit_time(pid, r["id"], start=2.0)

    from fastapi.testclient import TestClient
    from editor_app.main import app
    store.make_plan(pid)
    row = next(x for x in store.view(pid)["plan"]["rows"] if x["type"] != "hook")
    c = TestClient(app)
    out = c.put(f"/api/projects/{pid}/gm1/row/{row['id']}/time", json={"start": row["t0"] + 0.3}).json()
    assert next(x for x in out["plan"]["rows"] if x["id"] == row["id"])["moved"]
    out = c.put(f"/api/projects/{pid}/gm1/row/{row['id']}/time", json={"snap": True}).json()
    assert not next(x for x in out["plan"]["rows"] if x["id"] == row["id"])["moved"]


def test_moving_one_row_only_touches_the_preview_parts_around_it(data):
    from editor_app.give_minute import preview
    ws = ex_words()
    p = planner.plan(ws, 57.2, use_llm=False)
    hook_end = p["rows"][0]["t1"]
    def keys():
        return preview.keys(planner.timeline(p["rows"], 57.2, hook_end), "base", 57.2, 30.0)
    k0 = keys()
    i = next(k for k, r in enumerate(p["rows"]) if r["t0"] > 24 and r["t1"] < 40)
    r, prev = p["rows"][i], p["rows"][i - 1]
    old = (prev["t0"], r["t1"])
    planner.retime(p, ws, 57.2, r["id"], start=r["t0"] + 0.4)
    r = p["rows"][i]
    changed = [k for k, (a, b) in enumerate(zip(k0, keys())) if a != b]
    wins = preview.windows(57.2, 30.0)
    assert changed and len(changed) <= 4 < len(wins)
    for k in changed:                                  # all of them lie around the row before (new stop) and the row itself
        a, b = wins[k][0] / 30.0, (wins[k][0] + wins[k][1]) / 30.0
        assert b > old[0] - 4.0 and a < max(old[1], r["t1"]) + 4.0
    planner.retime(p, ws, 57.2, r["id"], snap=True)
    assert keys() == k0                                # back on the words = the old pieces fit again


def test_the_hook_row_takes_her_own_start_and_stop_time(data):
    """Her wish 15 Dec: the times of the hook can be changed like those of every other row."""
    ws = ex_words()
    p = planner.plan(ws, 57.2, use_llm=False)
    hook = p["rows"][0]
    assert hook["type"] == "hook" and hook["t0"] == 0.0
    t1 = hook["t1"]
    planner.retime(p, ws, 57.2, hook["id"], end=t1 - 1.0)            # an earlier stop
    hook = p["rows"][0]
    assert hook["t0"] == 0.0 and abs(hook["t1"] - (t1 - 1.0)) < 0.02
    assert hook["items"] and all(it["t1"] <= hook["t1"] + 0.21 for it in hook["items"])
    planner.retime(p, ws, 57.2, hook["id"], start=0.6)                # a later start: nothing of it before
    hook = p["rows"][0]
    assert abs(hook["t0"] - 0.6) < 0.02 and all(it["t0"] >= hook["t0"] - 0.01 for it in hook["items"])
    planner.retime(p, ws, 57.2, hook["id"], snap=True)                # back to the rule
    hook = p["rows"][0]
    assert hook["t0"] == 0.0 and hook["t1"] == t1


def test_her_own_text_for_a_row_keeps_the_times_of_the_spoken_words(data):
    """Her wish 15 Dec: the text of every effect can be changed, like in the normal effects."""
    ws = ex_words()
    p = planner.plan(ws, 57.2, use_llm=False)
    r = next(r for r in p["rows"] if r["type"] == "wordpop" and r["w1"] - r["w0"] >= 2)
    rid, t0, t1 = r["id"], r["t0"], r["t1"]
    planner.retext(p, ws, 57.2, rid, "this is *mine* now okay")
    r = next(x for x in p["rows"] if x["id"] == rid)
    row = next(x for x in planner.table(p["rows"]) if x["id"] == rid)
    assert row["own_text"] and row["say"] == "this is *mine* now okay"
    shown = " ".join(x["text"] for x in row["screen"]).lower()
    assert "mine" in shown and (r["t0"], r["t1"]) == (t0, t1)
    assert not any("not spoken" in f for f in r["flags"])               # her own words are her decision
    assert all(t0 - 0.01 <= it["t0"] <= t1 for it in r["items"])
    planner.retext(p, ws, 57.2, rid, "")                                  # empty = her spoken words again
    row = next(x for x in planner.table(p["rows"]) if x["id"] == rid)
    assert not row["own_text"] and "mine" not in row["text"].lower()
    hook = p["rows"][0]
    with pytest.raises(UserError, match="same number"):
        planner.retext(p, ws, 57.2, hook["id"], "give me a minute")
    planner.retext(p, ws, 57.2, hook["id"], hook["spoken"].replace("minute", "MINUTE!"))
    assert p["rows"][0]["items"]


def test_her_own_size_and_position_move_and_scale_what_a_row_draws(data):
    """Her wish 15 Dec: bigger / smaller and positioning per row, like in the normal effects."""
    import numpy as np
    from editor_app.give_minute import render
    ws = ex_words()
    p = planner.plan(ws, 57.2, use_llm=False)
    r = next(r for r in p["rows"] if r["type"] == "wordpop")
    rid = r["id"]
    def ink(plan):
        row = next(x for x in plan["rows"] if x["id"] == rid)
        rr = render.Renderer(planner.timeline([row], 57.2, None), 480, 270, 30.0, 57.2)
        base = np.full((270, 480, 3), 90, np.uint8)
        out = rr.frame(base.copy(), int((row["t1"] - 0.1) * 30))
        d = np.abs(out.astype(int) - 90).sum(axis=2) > 40
        ys, xs = np.nonzero(d)
        return d.sum(), xs.mean(), ys.mean()
    n0, x0, y0 = ink(p)
    assert n0 > 50
    planner.relook(p, ws, 57.2, rid, scale=1.5)
    n1, x1, y1 = ink(p)
    assert n1 > n0 * 1.6 and abs(x1 - x0) < 40 and abs(y1 - y0) < 40        # bigger, around the same middle
    planner.relook(p, ws, 57.2, rid, scale=1.0, dx=10, dy=-10)
    n2, x2, y2 = ink(p)
    assert abs(n2 - n0) < n0 * 0.15 and 40 < x2 - x0 < 56 and -34 < y2 - y0 < -20   # 10 % of 480 / 270
    row = next(x for x in planner.table(p["rows"]) if x["id"] == rid)
    assert row["own_look"] and row["adj"] == {"scale": 1.0, "dx": 10.0, "dy": -10.0}
    planner.relook(p, ws, 57.2, rid, reset=True)
    assert ink(p) == (n0, x0, y0) and "adj" not in next(x for x in p["rows"] if x["id"] == rid)


def test_the_countdown_start_is_hers_to_set(data):
    ws = ex_words()
    p = planner.plan(ws, 57.2, use_llm=False)
    def t0():
        s = planner.timer_start(p)
        tl = [it for it in planner.timeline(p["rows"], 57.2, s) if it["type"] == "timer"]
        return tl[0]["t0"] if tl else None
    assert t0() == p["hook_end"]
    planner.set_timer(p, 57.2, t0=9.5)
    assert t0() == 9.5
    planner.set_timer(p, 57.2, off=True)
    assert t0() is None
    planner.set_timer(p, 57.2, reset=True)
    assert t0() == p["hook_end"]


def test_single_pieces_of_a_row_move_on_their_own(data):
    """Her wish 15 Dec: every piece can be placed by hand – also the two sides of a split card."""
    import numpy as np
    from editor_app.give_minute import render
    ws = [{"w": w, "s": 5 + i * 0.3, "e": 5.25 + i * 0.3} for i, w in enumerate("what can I say no to what can I delegate".split())]
    r = planner._row(ws, 0, len(ws) - 1, "cutaway", "split", "test")
    rows = planner.finish([r], ws, 12.0, None)
    it = next(i for i in rows[0]["items"] if i["type"] == "cutaway")
    assert "SAY NO TO" in str(it["params"]["left"]) and "DELEGATE" in str(it["params"]["right"])
    ps = planner.pieces(rows[0])
    assert [p["id"][-1] for p in ps] == ["L", "R"] and "DELEGATE" in ps[1]["label"]
    def halves(rows):
        rr = render.Renderer(planner.timeline(rows, 12.0, None), 480, 270, 30.0, 12.0)
        bg = render.Renderer([{**it, "params": {**it["params"], "left": [], "right": []}, "adj": None}], 480, 270, 30.0, 12.0)
        f = int(8.5 * 30)
        d = np.abs(rr.frame(np.zeros((270, 480, 3), np.uint8), f).astype(int) - bg.frame(np.zeros((270, 480, 3), np.uint8), f)).sum(axis=2) > 60
        ys, xs = np.nonzero(d[:, :230]); ys2, xs2 = np.nonzero(d[:, 250:])
        return ys.mean(), ys2.mean()
    l0, r0 = halves(rows)
    plan = {"rows": rows}
    planner.relook(plan, ws, 12.0, rows[0]["id"], dy=-15, piece=ps[1]["id"])
    l1, r1 = halves(plan["rows"])
    assert abs(l1 - l0) < 2 and -50 < r1 - r0 < -30                       # only the right side went up (15 % of 270)
    planner.relook(plan, ws, 12.0, plan["rows"][0]["id"], reset=True)
    assert not plan["rows"][0].get("adj_parts")


def _ws(txt, t0=5.0):
    return [{"w": w, "s": round(t0 + i * 0.4, 2), "e": round(t0 + i * 0.4 + 0.3, 2)} for i, w in enumerate(txt.split())]


def test_words_she_keeps_stay_on_their_moment_and_a_slash_makes_her_own_pieces():
    """Her report 15 Dec: show only part of a sentence; work / family / people's problems / everything one note each;
    'it's not you' must not lose its beginning."""
    ws = _ws("listen to me you're not weak you're exhausted from being too strong for too long")
    new, _ = builders.respell(ws, "listen to me / you're not weak / you're *exhausted*")
    assert [w["w"] for w in new] == "listen to me you're not weak you're exhausted".split()
    assert [w["s"] for w in new] == [w["s"] for w in ws[:8]]                     # kept words keep their spoken time
    assert [i for i, w in enumerate(new) if w.get("brk")] == [3, 6]
    it = builders.build("cutaway", "flip", new, 12.0, [], {})[0]["params"]
    assert [x["text"] for x in it["lead"]] == ["listen to", "me"] and len(it["then"]) == 2
    new, _ = builders.respell(ws, "you're exhausted for too long")               # words from the middle and the end
    assert new[1]["s"] == ws[7]["s"] and new[-1]["s"] == ws[-1]["s"]
    notes = builders.build("paper_notes", "", _ws("work family people's problems everything"), 9.0, [], {})[0]["params"]["notes"]
    assert [n["text"] for n in notes] == ["work", "family", "people's problems", "everything"]
    g = builders.build("giant_behind", "full", _ws("it's not you it's what you're carrying"), 9.0, [6], {})[0]["params"]
    assert g["small"]["text"] == "it's not you it's what you're" and g["text"] == "CARRYING"
