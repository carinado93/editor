"""Claude über die offizielle Schnittstelle (API): ein Klick, beste Texte.

- Der Schlüssel steht nur auf Carinas PC in der Datei `.env` (nie im Code, nicht im Git).
- Kosten: nur was genutzt wird (Guthaben auf console.anthropic.com), ca. 0,05–0,10 $ pro Reel-Text.
- Modell: Claude Opus 5.5 (beste Qualität). Antworten im festen JSON-Format, damit die App sie direkt übernimmt.
- Falls Claude eine Anfrage aus Sicherheitsgründen ablehnt, übernimmt automatisch ein anderes Claude-Modell
  ("fallbacks": "default").
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

from .config import ROOT
from .errors import UserError

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")
ENV_FILE = ROOT / ".env"
KEY_NAME = "ANTHROPIC_API_KEY"


# ---------- Schlüssel ----------

def _read_env_file() -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def load_key() -> str:
    key = _read_env_file().get(KEY_NAME) or os.environ.get(KEY_NAME, "")
    if key:
        os.environ[KEY_NAME] = key
    return key


def masked() -> str:
    k = load_key()
    return f"{k[:10]}…{k[-4:]}" if len(k) > 16 else ""


def save_key(key: str) -> None:
    key = key.strip()
    if not re.fullmatch(r"sk-ant-[A-Za-z0-9_\-]{20,}", key):
        raise UserError("That does not look like a Claude key. It starts with \"sk-ant-\". "
                        "Please copy the whole key from console.anthropic.com.")
    _check(key)
    lines = [ln for ln in (ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else [])
             if not ln.startswith(KEY_NAME + "=")]
    lines.append(f"{KEY_NAME}={key}")
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.environ[KEY_NAME] = key
    _remember(True)


def delete_key() -> None:
    if ENV_FILE.exists():
        lines = [ln for ln in ENV_FILE.read_text(encoding="utf-8").splitlines() if not ln.startswith(KEY_NAME + "=")]
        ENV_FILE.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    os.environ.pop(KEY_NAME, None)


def available() -> bool:
    return bool(load_key())


# ---------- Aufrufe ----------

def _client(key: str | None = None):
    import anthropic

    k = key or load_key()
    if not k:
        raise ClaudeError("no_key", "Claude still needs your key. Please enter it under \"Settings\" at the top.")
    return anthropic.Anthropic(api_key=k, timeout=180, max_retries=2)


class ClaudeError(UserError):
    """A problem with Claude, already in plain words for Carina. `code` says which kind, so every screen can react
    the same way: no_key, auth, permission, billing, rate, overloaded, timeout, network, model, bad_request, server,
    refusal, unreadable, other."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


MSG_AUTH = ("Your Claude key is no longer valid (expired or deleted). Create a new key on console.anthropic.com "
            "and paste it in Settings.")
MSG_BILLING = ("Your Claude credit is used up. Please top up on console.anthropic.com → Billing (e.g. $10). "
               "The key itself is fine.")
CHECK_SECONDS = 300          # how long a key check is trusted before Settings asks Claude again
_health: dict = {}           # {"key": …, "valid": True/False/None, "code": …, "problem": …, "at": time}


def _remember(valid: bool | None, code: str = "", problem: str = "") -> None:
    _health.clear()
    _health.update(key=load_key(), valid=valid, code=code, problem=problem, at=time.time())


def _explain(exc: Exception) -> ClaudeError:
    """One place that turns every failure of a Claude call into a clear sentence (used by all features)."""
    import anthropic

    if isinstance(exc, ClaudeError):
        return exc
    msg = str(getattr(exc, "message", "") or exc)
    low = msg.lower()
    status = getattr(exc, "status_code", None)
    body = getattr(exc, "body", None)
    kind = ""
    if isinstance(body, dict):
        kind = str((body.get("error") or {}).get("type", "") if isinstance(body.get("error"), dict) else body.get("type", ""))
    billing = (status == 402 or kind == "billing_error" or "credit balance" in low or "credit" in low and "low" in low
               or "billing" in low or isinstance(exc, getattr(anthropic, "EnforcedSpendLimitReachedError", ())))
    if billing and not isinstance(exc, anthropic.AuthenticationError):
        return ClaudeError("billing", MSG_BILLING)
    if isinstance(exc, anthropic.AuthenticationError):
        return ClaudeError("auth", MSG_AUTH)
    if isinstance(exc, anthropic.PermissionDeniedError):
        return ClaudeError("permission", "This Claude key is not allowed to do this (" + msg[:160] + "). Please check the "
                           "key on console.anthropic.com or create a new one.")
    if isinstance(exc, anthropic.RateLimitError):
        return ClaudeError("rate", "Claude is busy right now (too many requests). Please try again in a minute.")
    if isinstance(exc, anthropic.NotFoundError):
        return ClaudeError("model", f"Claude does not know the model \"{MODEL}\" for this key ({msg[:120]}).")
    if isinstance(exc, anthropic.BadRequestError):
        return ClaudeError("bad_request", "Claude could not handle the request: " + msg[:200])
    if isinstance(exc, anthropic.APITimeoutError):
        return ClaudeError("timeout", "Claude took too long to answer. Please try again.")
    if isinstance(exc, anthropic.APIConnectionError):
        return ClaudeError("network", "No connection to Claude. Please check your internet.")
    if isinstance(exc, anthropic.APIStatusError):
        if status == 529 or "overloaded" in low:
            return ClaudeError("overloaded", "Claude is overloaded right now. Please try again in a minute.")
        return ClaudeError("server", f"Claude reported an error ({status}). Please try again.")
    return ClaudeError("other", "Claude did not answer: " + msg[:200])


def _fail(exc: Exception) -> ClaudeError:
    """Explain + write the full error to the server console + remember what it says about the key."""
    err = _explain(exc)
    if not isinstance(exc, ClaudeError):
        print(f"[claude] call failed ({err.code}): {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        traceback.print_exception(type(exc), exc, exc.__traceback__, file=sys.stderr)
    if err.code in ("auth", "permission", "billing"):
        _remember(False, err.code, str(err))
    return err


def _check(key: str, quick: bool = False) -> None:
    """Schlüssel mit einer winzigen Anfrage prüfen (kostet weniger als 0,001 $)."""
    try:
        client = _client(key)
        if quick:                                   # opening Settings must never hang
            client = client.with_options(timeout=20, max_retries=0)
        client.messages.create(model=MODEL, max_tokens=16, messages=[{"role": "user", "content": "Hi"}],
                                     output_config={"effort": "low"})
    except Exception as exc:  # noqa: BLE001
        raise _explain(exc) from exc


def status(force: bool = False) -> dict:
    """For Settings and every screen that offers Claude: is a key saved, and does it still work? The check is one
    tiny request, at most every few minutes; a failed real call (expired key, no credit) is remembered at once."""
    key = load_key()
    out = {"configured": bool(key), "masked": masked(), "model": MODEL, "valid": None, "code": "", "problem": ""}
    if not key:
        return out
    fresh = _health.get("key") == key and time.time() - _health.get("at", 0) < CHECK_SECONDS
    if force or not fresh:
        try:
            _check(key, quick=True)
            _remember(True)
        except ClaudeError as err:
            if err.code in ("auth", "permission", "billing"):
                _remember(False, err.code, str(err))
            else:                                   # no internet, busy …: this says nothing about the key
                _remember(None, err.code, str(err))
    out.update(valid=_health.get("valid"), code=_health.get("code", ""), problem=_health.get("problem", ""))
    return out


def _create(timeout: float | None = None, **kwargs):
    """Anfrage mit automatischem Ausweichen auf ein anderes Modell, falls Claude ablehnt."""
    import anthropic

    client = _client()
    if timeout:
        client = client.with_options(timeout=timeout)
    try:
        try:
            resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
        except anthropic.BadRequestError as exc:
            if "fallback" not in str(exc).lower():
                raise
            resp = client.messages.create(**kwargs)  # Ausweich-Funktion nicht verfügbar → normal anfragen
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from exc
    _remember(True)
    return resp


def _text(resp) -> str:
    if getattr(resp, "stop_reason", "") == "refusal":
        raise ClaudeError("refusal", "Claude declined this request. Please phrase the idea a bit differently.")
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()


def ask_json(prompt: str, schema: dict, system: str = "", effort: str = "medium",
             images: list[str] | None = None) -> dict:
    """images: JPEG-Bilder als Base64 (z. B. Standbilder aus dem Clip), damit Claude sieht, worum es geht."""
    content: list | str = prompt
    if images:
        content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b}}
                   for b in images] + [{"type": "text", "text": prompt}]
    resp = _create(model=MODEL, max_tokens=16000, system=system or "Du antwortest ausschließlich im verlangten JSON.",
                   messages=[{"role": "user", "content": content}],
                   output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}})
    text = _text(resp)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        try:
            if m:
                return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
        cut = getattr(resp, "stop_reason", "") == "max_tokens"
        print(f"[claude] answer could not be read (stop_reason={getattr(resp, 'stop_reason', '')}): {text[:2000]}",
              file=sys.stderr, flush=True)
        raise ClaudeError("unreadable", "Claude's answer was cut off before it was finished. Please try again." if cut
                          else "Claude's answer could not be read. Please try again.")


def ask_raw(prompt: str, schema: dict, system: str = "", effort: str = "medium", timeout: float | None = None) -> dict:
    """Like ask_json, but returns the raw text and how the answer ended, so the caller can rescue a cut-off answer:
    {"text", "stop_reason", "model"}."""
    resp = _create(timeout=timeout, model=MODEL, max_tokens=16000,
                   system=system or "You answer only in the requested JSON.",
                   messages=[{"role": "user", "content": prompt}],
                   output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}})
    return {"text": _text(resp), "stop_reason": getattr(resp, "stop_reason", ""), "model": getattr(resp, "model", MODEL)}


def chat(messages: list[dict], system: str) -> str:
    clean = [{"role": m["role"], "content": str(m["content"])} for m in messages
             if m.get("role") in ("user", "assistant") and str(m.get("content", "")).strip()]
    if not clean or clean[-1]["role"] != "user":
        raise UserError("Please write a message first.")
    resp = _create(model=MODEL, max_tokens=8000, system=system, messages=clean, output_config={"effort": "medium"})
    return _text(resp)


# ---------- Antwort-Formate ----------

def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or list(props), "additionalProperties": False}


_STR = {"type": "string"}
_STRS = {"type": "array", "items": {"type": "string"}}

REEL_SCHEMA = _obj({"scenes": _STRS, "caption": _STR, "hashtags": _STRS, "cover_text": _STR, "shorts_title": _STR})
YOUTUBE_SCHEMA = _obj({"seo_keyword": _STR, "titles": _STRS, "thumb_hooks": _STRS, "chapters": {"type": "array", "items": _obj({"time": _STR, "title": _STR})},
                       "description": _STR, "tags": _STRS, "hashtags": _STRS})


def chat_system(language: str = "en") -> str:
    from . import meta

    style = ""
    for name in ("KARUSSELL_STIL.md", "THUMBNAIL_STIL.md"):
        p = ROOT / "docs" / name
        if p.exists():
            style += "\n\n" + p.read_text(encoding="utf-8")[:6000]
    return (f"Du bist die Social-Media-Partnerin von Carina Dorca, Stress- und Burnout-Coachin "
            f"(Instagram @carina.dorca auf Englisch, @carinadorca.coach auf Deutsch, YouTube @Cary-redet). "
            f"Du hilfst bei Ideen, Hooks, Reel-Skripten, Captions, Karussell-Texten und YouTube-Texten. "
            f"Antworte in der Sprache, in der Carina schreibt, kurz und konkret, in ihrer warmen, direkten Stimme. "
            f"Hashtags immer genau 5. Bei Skripten: erst Vorschlag, dann Carinas Freigabe.\n\n{meta.GUARDRAILS}"
            f"\n\nCarinas Gestaltungs-Stil (zur Orientierung):{style}")
