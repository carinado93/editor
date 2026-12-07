"""Safe file writing on Windows.

os.replace() fails with "PermissionError: [WinError 5] Zugriff verweigert" while another program has the target
file open for a moment – typically the virus scanner, OneDrive/Google Drive sync or the Windows search indexer
right after the file was written. That is temporary, so we retry for a few seconds, and as a last resort write the
file directly instead of failing the whole action.
"""
from __future__ import annotations

import os
import threading
import time
import uuid
from pathlib import Path


def replace(tmp: Path | str, dst: Path | str, tries: int = 40) -> None:
    tmp, dst = Path(tmp), Path(dst)
    delay = 0.05
    for k in range(tries):
        try:
            os.replace(tmp, dst)
            return
        except PermissionError:
            if k == tries - 1:
                break
            time.sleep(delay)
            delay = min(0.4, delay * 1.6)
    # still locked: copy the content over (keeps working even if a scanner holds the file open briefly)
    data = tmp.read_bytes()
    for k in range(10):
        try:
            dst.write_bytes(data)
            break
        except PermissionError:
            if k == 9:
                raise
            time.sleep(0.3)
    try:
        tmp.unlink()
    except OSError:
        pass


def write_text(path: Path | str, text: str, encoding: str = "utf-8") -> None:
    """Atomic write with a unique temp name (two writers never share one .tmp file)."""
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(text, encoding=encoding)
    replace(tmp, path)
