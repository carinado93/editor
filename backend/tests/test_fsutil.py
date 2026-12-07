"""Windows 'Zugriff verweigert' while a scanner/sync holds the file: retry, then fall back to a direct write."""
import os

from editor_app import fsutil


def test_replace_retries_when_target_is_briefly_locked(tmp_path, monkeypatch):
    dst = tmp_path / "project.json"
    dst.write_text("old", encoding="utf-8")
    real = os.replace
    calls = {"n": 0}

    def flaky(a, b):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError(5, "Zugriff verweigert")
        return real(a, b)
    monkeypatch.setattr(fsutil.os, "replace", flaky)
    fsutil.write_text(dst, "new")
    assert dst.read_text(encoding="utf-8") == "new" and calls["n"] == 3
    assert not list(tmp_path.glob("*.tmp"))


def test_replace_falls_back_to_direct_write(tmp_path, monkeypatch):
    dst = tmp_path / "project.json"
    dst.write_text("old", encoding="utf-8")

    def locked(a, b):
        raise PermissionError(5, "Zugriff verweigert")
    monkeypatch.setattr(fsutil.os, "replace", locked)
    monkeypatch.setattr(fsutil.time, "sleep", lambda s: None)
    fsutil.write_text(dst, "new")
    assert dst.read_text(encoding="utf-8") == "new"
    assert not list(tmp_path.glob("*.tmp"))
