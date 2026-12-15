"""The main thumbnail design "Give me 1 minute": side detection, text never on her, sizes, contrast, store + API."""
import numpy as np
import pytest
from PIL import Image, ImageDraw

from editor_app import config, projects, thumbstore
from editor_app.give_minute import extras
from editor_app.give_minute import thumbnail as T

LILAC, BROWN = (122, 100, 158), (74, 58, 48)
HER = (20, 160, 60)               # a colour that is nowhere else


def scene(cx: float = 0.5, size=(2400, 1600), bg=(236, 232, 226), dark_left: bool = False, dark_right: bool = False):
    """A simple 'photo': bright room, she (head + body) around cx. → photo, face box 0…1, mask."""
    w, h = size
    img = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(img)
    if dark_left:
        d.rectangle((0, int(h * 0.3), int(w * 0.1), h), fill=(150, 30, 50))
    if dark_right:
        d.rectangle((int(w * 0.9), int(h * 0.3), w, h), fill=(150, 30, 50))
    mask = Image.new("L", size, 0)
    m = ImageDraw.Draw(mask)
    fw, fh = 0.11 * w * (1600 / h) * (h / 1600), 0.22 * h
    face = [cx - fw / w / 2, 0.2, cx + fw / w / 2, 0.2 + fh / h]
    for dr, fill in ((d, HER), (m, 255)):
        dr.ellipse((face[0] * w - 40, face[1] * h - 60, face[2] * w + 40, face[3] * h + 20), fill=fill)
        dr.rectangle(((cx - 0.17) * w, face[3] * h, (cx + 0.17) * w, h), fill=fill)
    return img, face, mask


def boxes_free_of_her(res: T.Result):
    """No text box touches her mask or her face; every box lies inside the picture."""
    k = T.LW / res.person.shape[1]
    for ln in res.lines:
        x0, y0, x1, y1 = ln["box"]
        assert 0 <= x0 < x1 <= T.LW and 0 <= y0 < y1 <= T.LH, ln
        assert x0 >= T.MARGIN - 8 and x1 <= T.LW - T.MARGIN + 2, ln
        part = res.person[int(y0 / k):int(y1 / k) + 1, int(x0 / k):int(x1 / k) + 1]
        assert (part > 110).sum() == 0, ("text on her", ln)
        if res.face_box:
            f = res.face_box
            assert x1 <= f[0] or x0 >= f[2] or y1 <= f[1] or y0 >= f[3], ("text on her face", ln)


def test_text_goes_to_the_other_side_and_she_can_flip_it():
    img, face, mask = scene(0.3)
    assert T.compose(img, {"topic": "ANXIETY"}, face, mask, width=960).side == "right"
    img, face, mask = scene(0.7)
    assert T.compose(img, {"topic": "ANXIETY"}, face, mask, width=960).side == "left"
    res = T.compose(img, {"topic": "ANXIETY", "side": "right"}, face, mask, width=960)       # her choice wins
    assert res.side == "right" and res.face_box[0] < T.LW / 2
    boxes_free_of_her(res)


def test_in_the_middle_the_calmer_brighter_edge_gets_the_text():
    img, face, mask = scene(0.48, dark_left=True)       # like the red chair on the left of her ANXIETY photo
    assert T.compose(img, {"topic": "ANXIETY"}, face, mask, width=960).side == "right"
    img, face, mask = scene(0.48, dark_right=True)      # like the cushions on the right of her sofa photo
    assert T.compose(img, {"topic": "ANXIETY"}, face, mask, width=960).side == "left"
    img, face, mask = scene(0.44)                       # both edges equal → away from where she is
    assert T.compose(img, {"topic": "ANXIETY"}, face, mask, width=960).side == "right"
    assert T.compose(img, {"topic": "X"}, None, None, width=960).side == "left"      # nothing known


@pytest.mark.parametrize("topic", ["FEAR", "ANXIETY", "STARTING OVER", "OVERTHINKING", "PEOPLE PLEASING AT WORK",
                                   "SELBSTZWEIFEL UND PERFEKTIONISMUS", "PROCRASTINATIONISM"])
@pytest.mark.parametrize("side", ["left", "right"])
def test_text_never_touches_her_or_leaves_the_picture(topic, side):
    for size, cx in (((2400, 1600), 0.5), ((1600, 2400), 0.45), ((1920, 1080), 0.5)):
        img, face, mask = scene(cx, size)
        res = T.compose(img, {"topic": topic, "side": side}, face, mask, width=960)
        assert res.image.size == (960, 540) and res.side == side
        assert [ln["kind"] for ln in res.lines][:3] == ["small", "middle", "middle"]
        boxes_free_of_her(res)
        fx = (res.face_box[0] + res.face_box[2]) / 2
        assert (fx > T.LW / 2) == (side == "left")


def test_topic_is_as_large_as_fits_on_one_or_two_lines():
    img, face, mask = scene(0.5)
    def topic(t):
        return [ln for ln in T.compose(img, {"topic": t, "side": "left"}, face, mask, width=960).lines if ln["kind"] == "topic"]
    one, two, long = topic("ANXIETY"), topic("STARTING OVER"), topic("PROCRASTINATIONISM")
    assert [ln["text"] for ln in one] == ["ANXIETY"]
    assert [ln["text"] for ln in two] == ["STARTING", "OVER"]            # two lines are bigger than one small line
    assert len(long) == 1 and long[0]["size"] < two[0]["size"] < one[0]["size"] <= T.TOPIC_MAX
    assert [ln["text"] for ln in topic("LETTING / GO")] == ["LETTING", "GO"]   # her own break
    middle = T.middle_lines("I'LL CHANGE YOUR PERCEPTION ABOUT")
    assert middle == ["I'LL CHANGE YOUR", "PERCEPTION ABOUT"]
    assert T.middle_lines(T.MIDDLES[0]) == ["I'LL CHANGE HOW YOU", "FEEL ABOUT"]


def test_colours_fonts_and_her_photo_untouched():
    img, face, mask = scene(0.5)
    res = T.compose(img, {"topic": "STARTING OVER", "side": "left"}, face, mask, width=1920)
    a = np.asarray(res.image).astype(int)
    for ln in res.lines:
        x0, y0, x1, y1 = ln["box"]
        reg = a[y0:y1, x0:x1]
        col = LILAC if ln["kind"] == "topic" else BROWN
        other = BROWN if ln["kind"] == "topic" else LILAC
        assert (np.abs(reg - col).sum(axis=2) < 30).sum() > 2000, ln
        assert (np.abs(reg - other).sum(axis=2) < 30).sum() == 0, ln
    her = np.abs(a - HER).sum(axis=2) < 12
    assert her.sum() > 100_000 and her[:, :T.LW // 2].sum() == 0          # she is there, on her side, unchanged colour
    assert res.lighten == 0 and not res.warnings and res.contrast["lilac"] >= T.MIN_CONTRAST["lilac"]


def test_dark_background_is_lightened_behind_the_text_only_and_small_topic_warns():
    img, face, mask = scene(0.5, bg=(60, 80, 90))
    res = T.compose(img, {"topic": "OVERTHINKING", "side": "right"}, face, mask, width=1920)
    assert res.lighten > 0 and res.notes
    plain = T.compose(img, {"topic": "OVERTHINKING", "side": "right", "lighten": 0}, face, mask, width=1920)
    assert plain.lighten == 0 and plain.contrast["lilac"] < res.contrast["lilac"]
    assert any("contrast" in w for w in plain.warnings)
    a, b = np.asarray(res.image).astype(int), np.asarray(plain.image).astype(int)
    f = res.face_box
    assert np.abs(a[f[1]:f[3], f[0]:f[2]] - b[f[1]:f[3], f[0]:f[2]]).max() == 0        # nothing lies on her face
    her = np.abs(b - HER).sum(axis=2) < 6
    assert np.abs(a[her] - b[her]).max() <= 6                                          # … nor on her body
    x0, y0, x1, y1 = res.lines[-1]["box"]
    assert a[y1 + 20:y1 + 60, x0:x1].mean() > b[y1 + 20:y1 + 60, x0:x1].mean() + 20   # but behind the text
    tiny = T.compose(img, {"topic": "PROCRASTINATIONISMUSPROBLEME", "side": "right"}, face, mask, width=960)
    assert tiny.topic_px_small < T.SMALL_TOPIC_PX and any("small in the feed" in w for w in tiny.warnings)
    boxes_free_of_her(tiny)


def test_final_jpg_is_1920x1080_under_2_mb_even_for_a_noisy_photo(tmp_path):
    rng = np.random.default_rng(1)
    img, face, mask = scene(0.5, (3000, 2000))
    noisy = Image.fromarray(np.clip(np.asarray(img).astype(int) + rng.integers(-60, 60, (2000, 3000, 3)), 0, 255).astype(np.uint8))
    res = T.compose(noisy, {"topic": "ANXIETY"}, face, mask, width=3840)
    info = extras.save_thumbnail(res.image, tmp_path / "t.jpg")
    assert Image.open(tmp_path / "t.jpg").size == (1920, 1080) and info["bytes"] < 2_000_000
    assert res.small().size == (320, 180)


def test_no_topic_shows_a_placeholder_and_manual_controls_work():
    img, face, mask = scene(0.5)
    res = T.compose(img, {"side": "left"}, face, mask, width=960)
    assert res.placeholder and " ".join(ln["text"] for ln in res.lines if ln["kind"] == "topic") == T.PLACEHOLDER
    base = T.compose(img, {"topic": "ANXIETY", "side": "left"}, face, mask, width=960)
    small = T.compose(img, {"topic": "ANXIETY", "side": "left", "size": 0.7}, face, mask, width=960)
    down = T.compose(img, {"topic": "ANXIETY", "side": "left", "ypos": 0.5}, face, mask, width=960)
    zoom = T.compose(img, {"topic": "ANXIETY", "side": "left", "zoom": 1.5, "dx": 0.05, "dy": -0.05}, face, mask, width=960)
    assert small.lines[0]["size"] < base.lines[0]["size"] and small.lines[-1]["size"] < base.lines[-1]["size"]
    assert down.lines[0]["box"][1] > base.lines[0]["box"][1]
    assert zoom.face_box[3] - zoom.face_box[1] > base.face_box[3] - base.face_box[1]
    for r in (small, down, zoom):
        boxes_free_of_her(r)


# ---------------------------------------------------------------- store + API

@pytest.fixture
def own(monkeypatch, tmp_path):
    monkeypatch.setattr(thumbstore, "OWN", tmp_path / "own")
    monkeypatch.setattr(config, "PROJECTS_DIR", tmp_path / "projekte")
    monkeypatch.setattr(projects, "PROJECTS_DIR", tmp_path / "projekte")
    (tmp_path / "projekte").mkdir()

    def fake_set_photo(wid, img, source):          # no models in tests: the cut-out of the scene is known
        d = thumbstore.wdir(wid)
        photo, face, mask = scene(0.48, dark_left=True)
        photo.save(d / "photo.png")
        mask.save(d / "mask.png")
        photo.convert("RGBA").save(d / "cut.png")
        st = thumbstore.load(wid)
        st.update(photo="photo.png", cutout="cut.png", photo_face=face, face=face, photo_source=source, photo_v=1)
        return thumbstore._save(wid, st)
    monkeypatch.setattr(thumbstore, "set_photo", fake_set_photo)
    return tmp_path


def test_store_preview_final_and_photos_used_before(own):
    from editor_app.errors import UserError
    wid = thumbstore.new_own()
    with pytest.raises(UserError):
        thumbstore.gm1_render(wid, {"topic": "ANXIETY"})                   # no photo yet
    thumbstore.set_photo(wid, None, "upload")
    st = thumbstore.gm1_render(wid, None)                                  # one upload → a preview with defaults
    d = thumbstore.wdir(wid)
    g = st["gm1"]
    assert Image.open(d / g["preview"]).size == (1280, 720) and Image.open(d / g["small"]).size == (320, 180)
    assert g["info"]["side"] == "right" and g["info"]["placeholder"] and g["opts"]["small"] == T.DEFAULT_SMALL
    with pytest.raises(UserError):
        thumbstore.gm1_render(wid, None, final=True)                       # no download with the placeholder topic
    st = thumbstore.gm1_render(wid, {"topic": "anxiety", "middle": T.MIDDLES[1], "side": "left"}, final=True)
    fin = st["gm1"]["final"]
    assert Image.open(d / fin["file"]).size == (1920, 1080) and fin["bytes"] < 2_000_000 and fin["file"].endswith(".jpg")
    assert st["gm1"]["info"]["side"] == "left" and st["gm1"]["info"]["lines"][-1]["text"] == "ANXIETY"
    assert thumbstore.file(wid, fin["file"]).exists()
    # a second thumbnail can take the same photo again, cut-out included
    other = thumbstore.new_own() + "b"
    thumbstore.wdir(other)
    assert [p["src"] for p in thumbstore.photos(skip=other)] == [wid]
    assert Image.open(thumbstore.photo_thumb(wid)).size[0] <= 360
    st2 = thumbstore.use_photo(other, wid)
    assert st2["photo_source"] == "used before" and st2["photo_face"] == st["photo_face"]
    assert thumbstore.gm1_render(other, {"topic": "FEAR"})["gm1"]["info"]["lines"][-1]["text"] == "FEAR"
    with pytest.raises(UserError):
        thumbstore.use_photo(other, "../etc")


def test_api_routes_and_topic_from_the_project_plan(own):
    import json

    from fastapi.testclient import TestClient

    from editor_app import main
    c = TestClient(main.app)
    assert c.get("/api/thumbmaker/photos").json() == {"photos": []}
    assert not (own / "own" / "photos").exists()                           # "photos" is not taken for a thumbnail id
    wid = c.post("/api/thumbmaker").json()["wid"]
    thumbstore.set_photo(wid, None, "upload")
    r = c.put(f"/api/thumbmaker/{wid}/gm1", json={"topic": "Starting over", "size": 9, "zoom": "x"})
    assert r.status_code == 200
    g = r.json()["gm1"]
    assert g["opts"]["size"] == 1.4 and g["opts"]["zoom"] == 1.0           # wrong values are clamped, not crashed on
    assert [ln["text"] for ln in g["info"]["lines"]][-2:] == ["STARTING", "OVER"]
    assert c.get(f"/api/thumbmaker/{wid}/file/{g['preview']}").headers["content-type"] == "image/jpeg"
    f = c.post(f"/api/thumbmaker/{wid}/gm1/final", json=g["opts"]).json()["gm1"]["final"]
    assert f["width"] == 1920 and f["height"] == 1080 and f["bytes"] < 2_000_000
    assert c.get(f"/api/thumbmaker/photos/{wid}/thumb").status_code == 200
    # a project with a Give-me-1-minute plan: its topic is the hint
    pid = "proj-one"
    (own / "projekte" / pid / "gm1").mkdir(parents=True)
    (own / "projekte" / pid / "project.json").write_text(json.dumps({"id": pid, "name": "My video"}), encoding="utf-8")
    assert c.get(f"/api/thumbmaker/{pid}").json()["gm1_hint"] == {}
    (own / "projekte" / pid / "gm1" / "state.json").write_text(json.dumps({"plan": {"topic": "anxiety"}}), encoding="utf-8")
    assert c.get(f"/api/thumbmaker/{pid}").json()["gm1_hint"] == {"topic": "ANXIETY"}
    thumbstore.set_photo(pid, None, "upload")
    g = c.put(f"/api/thumbmaker/{pid}/gm1", json={}).json()["gm1"]         # nothing typed yet → the plan's topic
    assert g["opts"]["topic"] == "ANXIETY" and not g["info"]["placeholder"]
    assert c.get(f"/api/thumbmaker/{wid}").json()["gm1_hint"] == {}        # without a project nothing is prefilled
