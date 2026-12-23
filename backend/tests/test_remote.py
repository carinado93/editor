"""Phone access: only this PC gets in without a login; settings can only be changed at the PC."""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def remote(tmp_path, monkeypatch):
    from editor_app import remote as r
    monkeypatch.setattr(r, "FILE", tmp_path / "fernzugriff.json")
    r._fails.clear()
    return r


def test_password_login_and_tokens(remote):
    from editor_app.errors import UserError
    assert not remote.phone_enabled()
    with pytest.raises(UserError):
        remote.update(phone=True)                       # no password → stays off
    with pytest.raises(UserError):
        remote.set_password("short")
    remote.set_password("a good password")
    assert remote.update(phone=True)["phone"]
    assert "a good password" not in remote.FILE.read_text()
    with pytest.raises(UserError):
        remote.login("wrong", "1.2.3.4")
    tok = remote.login("a good password", "1.2.3.4")
    assert remote.valid(tok) and not remote.valid("nope") and not remote.valid(None)
    remote.set_password("another password")            # a new password signs every phone out
    assert not remote.valid(tok)
    for _ in range(5):
        with pytest.raises(UserError):
            remote.login("wrong", "9.9.9.9")
    with pytest.raises(UserError, match="wait"):
        remote.login("another password", "9.9.9.9")    # guessing is slowed down


def test_other_devices_need_the_login_and_cannot_change_settings(remote):
    from editor_app import main
    pc = TestClient(main.app)                                         # this PC
    phone = TestClient(main.app, client=("192.168.1.50", 50000), follow_redirects=False)
    assert pc.get("/api/remote").json()["on_this_pc"]
    assert phone.get("/api/projects").status_code == 403              # phone access is off
    assert pc.put("/api/remote", json={"password": "a good password"}).status_code == 200
    remote.update(phone=True)
    assert phone.get("/api/projects").status_code == 401
    assert phone.get("/").status_code == 303 and phone.get("/login").status_code == 200
    assert phone.post("/api/remote/login", json={"password": "nope"}).status_code == 400
    assert phone.post("/api/remote/login", json={"password": "a good password"}).status_code == 200
    assert phone.get("/api/projects").status_code == 200
    assert not phone.get("/api/remote").json()["on_this_pc"]
    r = phone.put("/api/remote", json={"phone": False})
    assert r.status_code == 400 and "PC" in r.json()["fehler"] and remote.phone_enabled()


def test_autostart_script_and_addresses(remote, tmp_path):
    s = remote.autostart_script(tmp_path / "my app")
    assert "start.bat" in s and "EDITOR_NO_BROWSER" in s and ", 7, False" in s
    for a in remote.addresses(8000):
        assert a["url"].startswith("http://") and a["url"].endswith(":8000") and "127." not in a["url"]
