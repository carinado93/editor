import sys, json, math, subprocess, functools
import numpy as np, cv2
from PIL import Image, ImageFilter, ImageDraw
ARGV = list(sys.argv)
_src = open('/home/claude/anx/scripts/render3.py').read()
exec(_src[:_src.rindex("if MODE == 'test':")])
V, MODE, OUT = ARGV[1], ARGV[2], ARGV[3]
MASKDIR = '/home/claude/v2/masks2/'
DUR = 57.237
_F = np.array(json.load(open('/home/claude/v2/faces.json')), np.float32)
B, LD, CR = BROWN, LILD, CREAM
HEADR.clear()

def draw_timer3(out, t):
    if t < 4.07: return
    sec = max(0, math.ceil(DUR - 0.05 - t - 1e-6))
    b = pill(sec); u = ease((t - 4.07) / 0.3)
    blend(out, b, W - b.shape[1] - 70 + (1 - u) * 500, H - b.shape[0] - 70, u)

# ---------------- paper notes ----------------
@functools.lru_cache(16)
def note_img(text, rot):
    f = font('inter', 112); tw = f.getlength(text)
    pw, ph = int(tw + 150), 260
    img = Image.new('RGBA', (pw + 200, ph + 200), (0, 0, 0, 0))
    sh = Image.new('RGBA', img.size, (0, 0, 0, 0)); ds = ImageDraw.Draw(sh)
    ds.rectangle((110, 125, 110 + pw, 125 + ph), fill=(40, 30, 25, 120))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(16)))
    d = ImageDraw.Draw(img)
    d.rectangle((100, 100, 100 + pw, 100 + ph), fill=(250, 246, 238, 255))
    d.line((130, 100 + ph - 50, 70 + pw, 100 + ph - 50), fill=LIL + (255,), width=4)
    d.text((100 + pw / 2, 100 + ph / 2 - 8), text, font=f, fill=BROWN + (255,), anchor='mm')
    # washi tape
    tape = Image.new('RGBA', (190, 70), LIL + (200,))
    tape = tape.rotate(-8, expand=True)
    img.alpha_composite(tape, (int(100 + pw / 2 - tape.size[0] / 2), 60))
    return img.rotate(rot, expand=True, resample=Image.BICUBIC)

NOTES = [(4.45, 'quit the job', 2330, 330, -5), (5.06, 'ended a relationship', 2420, 720, 4), (6.20, 'moved cities', 2380, 1110, -3)]
def draw_notes(fr, t):
    if not (4.45 <= t < 8.4): return
    for i, (ta, tx, x, y, rot) in enumerate(NOTES):
        if t < ta: continue
        img = note_img(tx, rot)
        u = ease((t - ta) / 0.28)
        px = x + (1 - u) * 1500; py = y - (1 - u) * 200
        r_extra = (1 - u) * 25
        if t >= 7.43:  # fall
            k = t - 7.43 - i * 0.06
            if k > 0:
                py += 3800 * k * k; r_extra += 60 * k * (1 if i % 2 else -1)
        im = img if abs(r_extra) < 0.5 else img.rotate(r_extra, expand=True, resample=Image.BILINEAR)
        blend(fr, im, px - (im.size[0] - img.size[0]) / 2, py)

# ---------------- stamp ----------------
@functools.lru_cache(16)
def stamp_img(text, size, rot, color):
    f = font('anton', size); tw = f.getlength(text)
    pw, ph = int(tw + size * 0.6), int(size * 1.35)
    img = Image.new('RGBA', (pw + 40, ph + 40), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    d.rounded_rectangle((20, 20, 20 + pw, 20 + ph), 30, outline=color + (255,), width=max(10, size // 14))
    d.text((20 + pw / 2, 20 + ph / 2 + size * 0.04), text, font=f, fill=color + (255,), anchor='mm')
    # grunge holes
    rng = np.random.default_rng(3); a = np.asarray(img).copy()
    holes = rng.random(a.shape[:2]) < 0.035
    a[holes, 3] = (a[holes, 3] * 0.2).astype(np.uint8)
    img = Image.fromarray(a).filter(ImageFilter.GaussianBlur(0.8))
    return img.rotate(rot, expand=True, resample=Image.BICUBIC)

def draw_stamp(fr, t, ta, text, cx, cy, size=300, rot=-12, color=LILD):
    if t < ta: return
    u = min(1, (t - ta) / 0.13); sc = 1.8 - 0.8 * ease(u)
    img = stamp_img(text, size, rot, color)
    if abs(sc - 1) > 0.01: img = img.resize((int(img.size[0] * sc), int(img.size[1] * sc)), Image.BILINEAR)
    blend(fr, img, cx - img.size[0] / 2, cy - img.size[1] / 2, min(1, u * 2) * 0.95)

def strike(fr, t, ta, x0, y0, x1, y1, col=LILD, wdt=18, dur=0.2):
    if t < ta: return
    u = ease((t - ta) / dur)
    cv2.line(fr, (int(x0), int(y0)), (int(x0 + (x1 - x0) * u), int(y0 + (y1 - y0) * u)), col, wdt, cv2.LINE_AA)

# ---------------- loading bar ----------------
def draw_loading(fr, t, x, y, wbar=1300, t0=18.0, t1=19.9):
    if t < t0: return
    u = ease((t - t0) / 0.2)
    pop_draw(fr, t, t0, 'evolving…', 'ital', 190, LD, x, y - 250, 'blur')
    p = min(1, max(0, (t - t0 - 0.1) / (t1 - t0 - 0.1)))
    p = 1 - (1 - p) ** 2
    h = 70
    ov = fr[int(y):int(y + h), int(x):int(x + wbar)]
    cv2.rectangle(fr, (int(x), int(y)), (int(x + wbar), int(y + h)), CREAM, -1)
    cv2.rectangle(fr, (int(x), int(y)), (int(x + wbar * p), int(y + h)), LILD, -1)
    cv2.rectangle(fr, (int(x), int(y)), (int(x + wbar), int(y + h)), BROWN, 6)
    pct = word_img(f'{int(round(p * 100))}%', 'anton', 150, BROWN)
    blend(fr, pct, x + wbar + 40 - 80, y - 60 - 80)

# ---------------- book page flip cutaway ----------------
PX, PY, PW, PH = 1150, 330, 1560, 1700
@functools.lru_cache(4)
def page_img(kind):
    img = Image.new('RGBA', (PW + 120, PH + 120), (0, 0, 0, 0))
    sh = Image.new('RGBA', img.size, (0, 0, 0, 0)); ds = ImageDraw.Draw(sh)
    ds.rectangle((70, 80, 70 + PW, 80 + PH), fill=(20, 12, 8, 150))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(25)))
    d = ImageDraw.Draw(img)
    d.rectangle((60, 60, 60 + PW, 60 + PH), fill=(250, 246, 238, 255))
    # spine shade
    for i in range(60):
        d.line((60 + i, 60, 60 + i, 60 + PH), fill=(200, 188, 170, int(120 * (1 - i / 60))))
    # faint text lines
    for k in range(9):
        yy = 60 + 820 + k * 90
        d.line((60 + 170, yy, 60 + PW - 170 - (k % 3) * 120, yy), fill=(225, 216, 202, 255), width=10)
    if kind == 'p1':
        d.text((60 + PW / 2, 60 + 330), 'PAGE', font=font('serif', 170), fill=BROWN + (255,), anchor='mm')
        d.text((60 + PW / 2, 60 + 580), '1', font=font('anton', 330), fill=BROWN + (255,), anchor='mm')
    else:
        d.text((60 + PW / 2, 60 + 250), 'chapter', font=font('ital', 230), fill=LILD + (255,), anchor='mm')
        d.text((60 + PW / 2, 60 + 520), 'TWO', font=font('anton', 300), fill=BROWN + (255,), anchor='mm')
        d.line((60 + PW / 2 - 260, 60 + 700, 60 + PW / 2 + 260, 60 + 700), fill=OLIVE + (255,), width=6)
        # cover the faint lines region for body text
        d.rectangle((60 + 120, 60 + 780, 60 + PW - 120, 60 + PH - 80), fill=(250, 246, 238, 255))
    return img

def cut_book(fr, t):
    # top line
    x = 260; y = 110
    for ta, wd, k, s, c in [(20.07, 'starting over', 'inter', 120, CR), (20.82, "isn't", 'inter', 120, LIL), (21.15, 'going back to', 'inter', 120, CR)]:
        pop_draw(fr, t, ta, wd, k, s, c, x, y, 'blur', glow=False); x += wlen(wd, k, s) + 40
    FLIP0, FLIP1 = 22.75, 23.25
    p2 = page_img('p2')
    p1 = page_img('p1')
    if t >= 21.6:
        blend(fr, p2 if t >= FLIP0 else p1, PX - 60, PY - 60, ease((t - 21.6) / 0.25) if t < 21.85 else 1)
    if t < FLIP0:
        if t >= 22.2:
            strike(fr, t, 22.2, PX + 380, PY + 470, PX + PW - 380, PY + 520, LILD, 26)
    elif t < FLIP1:
        u = (t - FLIP0) / (FLIP1 - FLIP0)
        cw = math.cos(u * math.pi / 2)
        a = np.asarray(p1).copy()
        # draw the strike onto the turning page
        cv2.line(a, (60 + 380, 60 + 470), (60 + PW - 380, 60 + 520), LILD + (255,), 26, cv2.LINE_AA)
        wnew = max(2, int(a.shape[1] * cw))
        tp = cv2.resize(a, (wnew, a.shape[0]), interpolation=cv2.INTER_AREA).astype(np.float32)
        tp[..., :3] *= (0.75 + 0.25 * cw)
        blend(fr, tp.astype(np.uint8), PX - 60, PY - 60)
    if t >= FLIP1:
        # right side lines on page 2
        pop_draw(fr, t, 23.30, 'same book.', 'ital', 150, BROWN, PX + 200, PY + 860, 'blur', glow=False)
        pop_draw(fr, t, 23.74, 'new chapter.', 'ital', 150, LILD, PX + 200 + wlen('same book. ', 'ital', 150), PY + 860, 'blur', glow=False)
        pop_draw(fr, t, 24.47, 'and this time', 'inter', 110, BROWN, PX + 200, PY + 1130, 'blur', glow=False)
        pop_draw(fr, t, 25.34, 'you know', 'inter', 110, BROWN, PX + 200, PY + 1290, 'blur', glow=False)
        pop_draw(fr, t, 26.00, 'the characters.', 'ital', 150, LILD, PX + 200 + wlen('you know ', 'inter', 110), PY + 1255, 'blur', glow=False)

# ---------------- counter + corporate->coach ----------------
def draw_career(fr, t):
    if not (26.77 <= t < 29.80): return
    fx, fy, fw, fh = face(27.5); x = fx + fw + 200
    pop_draw(fr, t, 26.77, 'I left a', 'ital', 190, B, x, 260, 'blur')
    if t >= 27.05:
        n = min(10, int(1 + (t - 27.05) / 0.05))
        u = ease((t - 27.05) / 0.15)
        img = word_img(f'{n} YEARS', 'anton', 330, LD)
        blend(fr, img, x - 80, 520 - 80 + (1 - u) * 40, u)
    pop_draw(fr, t, 27.44, 'corporate career', 'inter', 135, B, x, 960, 'blur')
    strike(fr, t, 28.15, x - 10, 960 + 75, x + wlen('corporate career', 'inter', 135) + 10, 960 + 60, LILD, 20)
    pop_draw(fr, t, 28.24, 'to become a', 'inter', 120, B, x, 1170, 'blur')
    pop_draw(fr, t, 28.55, 'coach.', 'ital', 300, LD, x + wlen('to become a ', 'inter', 120), 1080, 'smash')

# ---------------- scribble ----------------
def draw_scratch(fr, t, x, y, w, h, ta, dur=0.35):
    if t < ta: return
    u = min(1, (t - ta) / dur)
    rng = np.random.default_rng(11)
    n = 9; pts = []
    for i in range(n):
        xx = x + w * i / (n - 1)
        yy = y + (h * 0.15 if i % 2 == 0 else h * 0.85) + rng.integers(-25, 25)
        pts.append((int(xx), int(yy)))
    k = u * (n - 1)
    for i in range(int(k)):
        cv2.line(fr, pts[i], pts[i + 1], LILD, 16, cv2.LINE_AA)
    if int(k) < n - 1:
        a, b = pts[int(k)], pts[int(k) + 1]; f = k - int(k)
        cv2.line(fr, a, (int(a[0] + (b[0] - a[0]) * f), int(a[1] + (b[1] - a[1]) * f)), LILD, 16, cv2.LINE_AA)

# ---------------- checklist ----------------
CHECK = [(32.91, ['lead people']), (34.10, ['plan under pressure']), (36.02, ["see when someone's", 'about to break'])]
def draw_checklist(fr, t):
    if not (32.0 <= t < 39.5): return
    fx, fy, fw, fh = face(33.0); x = fx + fw + 190
    pop_draw(fr, t, 32.0, 'but I knew how to…', 'ital', 190, B, x, 230, 'blur')
    y = 520; sz = 125
    for ta, lines in CHECK:
        if t >= ta - 0.15:
            u = ease((t - ta + 0.15) / 0.2)
            bx, by = int(x), int(y + 10)
            ov = fr.copy()
            cv2.rectangle(fr, (bx, by), (bx + 105, by + 105), CREAM, -1)
            cv2.rectangle(fr, (bx, by), (bx + 105, by + 105), LILD, 9)
            if t >= ta:
                v = ease((t - ta) / 0.18)
                p0, p1, p2 = (bx + 20, by + 55), (bx + 45, by + 85), (bx + 95, by + 15)
                if v < 0.4:
                    q = v / 0.4; cv2.line(fr, p0, (int(p0[0] + (p1[0] - p0[0]) * q), int(p0[1] + (p1[1] - p0[1]) * q)), BROWN, 16, cv2.LINE_AA)
                else:
                    q = (v - 0.4) / 0.6
                    cv2.line(fr, p0, p1, BROWN, 16, cv2.LINE_AA)
                    cv2.line(fr, p1, (int(p1[0] + (p2[0] - p1[0]) * q), int(p1[1] + (p2[1] - p1[1]) * q)), BROWN, 16, cv2.LINE_AA)
            for j, ln in enumerate(lines):
                pop_draw(fr, t, ta - 0.1, ln, 'inter', sz, B, x + 150, y + j * sz * 1.15, 'blur')
        y += len(lines) * sz * 1.15 + 70
    pop_draw(fr, t, 38.30, "because I've been there too.", 'ital', 170, LD, x, y + 20, 'blur')

# ---------------- cutaway: wasn't new / new here ----------------
def cut_new(fr, t):
    FL = 41.05
    if t < FL:
        x = 900; y = 760
        pop_draw(fr, t, 39.50, 'I', 'ital', 340, CR, x, y, 'blur', glow=False)
        pop_draw(fr, t, 39.75, "wasn't", 'ital', 340, CR, x + wlen('I ', 'ital', 340), y, 'blur', glow=False)
        pop_draw(fr, t, 40.64, 'NEW', 'anton', 380, LIL, x + wlen("I wasn't ", 'ital', 340), y - 30, 'smash', glow=False)
        return
    u = ease((t - FL) / 0.22)
    grp = ct((L(('I ', 'ital', 340, CR), ("wasn't ", 'ital', 340, CR), ('NEW', 'anton', 380, LIL)),))
    sc = 1 - 0.55 * u
    gg = grp.resize((int(grp.size[0] * sc), int(grp.size[1] * sc)), Image.BILINEAR)
    if u < 1: gg = gg.filter(ImageFilter.GaussianBlur(int(10 * math.sin(u * math.pi))))
    gg = gg.rotate(90 * u, expand=True, resample=Image.BILINEAR)
    cx = W / 2 + (360 - W / 2) * u
    blend(fr, gg, cx - gg.size[0] / 2, H / 2 - gg.size[1] / 2)
    if u >= 1: cv2.rectangle(fr, (520, 620), (538, 1540), LIL, -1)
    x = 700; y = 860
    pop_draw(fr, t, 41.15, 'I was', 'inter', 260, CR, x, y, 'drop', glow=False)
    pop_draw(fr, t, 41.92, 'new', 'inter', 260, CR, x + wlen('I was ', 'inter', 260), y, 'drop', glow=False)
    hx = x + wlen('I was new ', 'inter', 260)
    pop_draw(fr, t, 42.42, 'HERE.', 'anton', 420, LIL, hx, y - 90, 'smash', glow=False)
    if t >= 42.55:
        v = ease((t - 42.55) / 0.25)
        cxp = int(hx + wlen('HERE', 'anton', 420) / 2); cyp = int(y - 220 - (1 - v) * 200)
        cv2.circle(fr, (cxp, cyp - 60), 70, LILD, -1)
        pts = np.array([[cxp - 60, cyp - 25], [cxp + 60, cyp - 25], [cxp, cyp + 90]], np.int32)
        cv2.fillPoly(fr, [pts], LILD, cv2.LINE_AA)
        cv2.circle(fr, (cxp, cyp - 60), 28, CREAM, -1)

# ---------------- cutaway: split saying / leaving ----------------
def cut_split(fr, t):
    u = ease((t - 49.97) / 0.25)
    cv2.line(fr, (W // 2, int(H / 2 - 700 * u)), (W // 2, int(H / 2 + 700 * u)), LIL, 10, cv2.LINE_AA)
    pop_draw(fr, t, 49.97, 'staying', 'inter', 170, CR, 700, 880, 'blur', glow=False)
    pop_draw(fr, t, 50.53, 'is easy.', 'ital', 170, CR, 700, 1090, 'blur', glow=False, op=0.8)
    pop_draw(fr, t, 51.18, 'leaving', 'anton', 330, CR, 2150, 620, 'smash', glow=False)
    pop_draw(fr, t, 51.82, 'takes', 'ital', 200, CR, 2150, 1010, 'blur', glow=False)
    pop_draw(fr, t, 52.31, 'GUTS.', 'anton', 520, LIL, 2150 + wlen('takes ', 'ital', 200), 860, 'smash', glow=False)

# ================= TIMELINE =================
WP3 = [
    dict(t0=0.0, t1=0.98, anchor='left', gap=110, words=[w(0.0, 'give', s=160), w(0.41, 'me', s=160)]),
    dict(t0=0.0, t1=0.98, anchor='right', words=[w(0.65, 'one', s=170)]),
    dict(t0=0.98, t1=1.60, anchor='xy', x=230, y=150, maxw=2000, words=[w(0.0, 'give me one', 'ital', 230)]),
    dict(t0=1.60, t1=4.45, anchor='xy', x=230, y=150, maxw=2400, words=[w(1.60, 'and', 'ital', 230), w(1.67, 'I', 'ital', 230), w(1.78, 'will', 'ital', 230)]),
    dict(t0=2.40, t1=4.45, anchor='low', y=1330, maxw=3000, words=[w(2.40, 'how', 'anton', 250), w(2.61, 'you', 'anton', 250), w(2.82, 'feel', 'anton', 250), w(3.08, 'about', 'anton', 250)]),
    dict(t0=8.20, t1=10.40, anchor='right', words=[w(8.20, 'and now'), w(8.69, "there's"), w(9.18, 'a voice'), w(9.68, 'telling you…')]),
    dict(t0=10.40, t1=11.40, anchor='xy', x=2150, y=230, maxw=1600, words=[w(10.40, '"I\'m back at…"', 'ital', 210)]),
    dict(t0=11.40, t1=14.43, anchor='left', words=[w(11.40, 'guess'), w(11.89, 'what')]),
    dict(t0=11.40, t1=14.43, anchor='xy', x=2150, y=230, maxw=1600, words=[w(12.30, 'that voice is', 'ital', 210)]),
    dict(t0=14.43, t1=20.07, anchor='right', y=330, words=[w(14.43, "you've", s=130), w(14.92, 'only', s=130), w(15.27, 'been at', s=130), w(15.83, 'zero', 'anton', 170, LD), w(16.18, 'once.', s=130), w(0, '\n'),
                                                            w(16.53, 'the day you', 'ital', 170), w(17.09, 'were born.', 'ital', 170, LD)]),
    dict(t0=29.80, t1=32.40, anchor='low', y=1300, maxw=2800, words=[w(29.80, 'people', s=140), w(30.17, 'thought', s=140), w(30.59, 'I', s=140), w(30.69, 'was', s=140), w(30.90, 'starting', s=140)]),
    dict(t0=42.97, t1=44.87, anchor='left', words=[w(42.97, 'people'), w(43.37, 'who'), w(43.60, 'start'), w(43.94, 'over')]),
    dict(t0=42.97, t1=47.0, anchor='right', y=560, words=[w(44.23, "didn't", 'ital', 220)]),
    dict(t0=44.87, t1=49.97, anchor='low', y=1360, maxw=2900, words=[w(44.87, "they're", s=120), w(45.24, 'the', s=120), w(45.42, 'only', s=120), w(45.65, 'ones', s=120), w(45.88, 'brave', s=120, c=LD), w(46.53, 'enough', s=120), w(46.86, 'to say:', s=120), w(0, '\n'),
                                                                     w(47.37, 'this life', 'anton', 230), w(48.16, "doesn't fit", 'anton', 230, LD), w(48.95, 'them', 'anton', 230), w(49.35, 'anymore.', 'ital', 250)]),
    dict(t0=52.63, t1=55.16, anchor='right', y=520, words=[w(52.63, 'you'), w(53.01, "didn't")]),
    dict(t0=54.50, t1=DUR + 1, anchor='xy', x=230, y=150, maxw=2400, words=[w(54.50, 'you', 'ital', 230), w(54.80, 'just', 'ital', 230)]),
    dict(t0=56.35, t1=DUR + 1, anchor='low', y=1380, maxw=2600, words=[w(56.35, 'more', 'inter', 200), w(56.72, 'of', 'inter', 200), w(56.94, 'them.', 'ital', 260, LD)]),
]

GIANTS3 = [
    dict(t0=0.98, t1=2.04, full='MINUTE', times=[0.0], size=950, color=LD),
    dict(t0=2.04, t1=3.39, full='CHANGE', times=[2.04], size=950, color=B),
    dict(t0=3.39, t1=4.45, full='STARTING OVER', times=[3.39, 3.86], size=950, color=LD),
    dict(t0=11.15, t1=14.43, full='0', times=[11.15], size=1500, color=B, dx=1000, cy=1000),
    dict(t0=55.16, t1=DUR + 1, full='STOPPED WASTING', times=[55.16, 55.76], size=900, color=LD, cy=760),
]

PUNCH3 = [(8.20, 10.40, 1.08), (29.80, 32.0, 1.12), (42.97, 44.87, 1.10)]

CUTS3 = [
    (20.07, 26.77, cut_book),
    (39.50, 42.97, cut_new),
    (49.97, 52.63, cut_split),
]

def render_so(fr, fi):
    global TOPO
    t = fi / FPS
    for (a, b, fn) in CUTS3:
        if a <= t < b:
            if TOPO is None: TOPO = make_topo()
            out = TOPO.copy(); fn(out, t); draw_timer3(out, t); return out
    orig = fr; out = fr
    for (a, b, z) in PUNCH3:
        if a <= t < b:
            cx, cy = face_center(t); out = zoom_about(fr, z, cx, cy); break
    if 13.45 <= t < 13.9:
        cx, cy = face_center(t); k = math.exp(-(t - 13.45) * 10)
        out = zoom_about(fr, 1.0 + 0.05 * (1 - k), cx, cy)
    out = out.copy() if out is fr else out
    draw_giants(out, orig if out is not orig else orig.copy(), t, fi, GIANTS3)
    draw_notes(out, t)
    # LYING stamp on the 0
    if 13.45 <= t < 14.43:
        draw_stamp(out, t, 13.45, 'LYING', 2900, 1000, 330, -12, LILD)
    for b in WP3: draw_wp(out, t, b)
    if 14.43 <= t < 20.07:
        fx, fy, fw, fh = face(16.0)
        draw_loading(out, t, fx + fw + 190, 1250, 1250)
    draw_career(out, t)
    if 29.80 <= t < 32.40:
        # "from scratch" big + scribble
        txt = 'from scratch'; s = 260
        wd = wlen(txt, 'anton', s); x = 2330 - wd / 2; y = 1560
        pop_draw(out, t, 31.37, txt, 'anton', s, B, x, y, 'smash')
        draw_scratch(out, t, x - 30, y + 10, wd + 60, s * 0.95, 31.85)
    draw_checklist(out, t)
    if 44.64 <= t < 47.0:
        fx, fy, fw, fh = face(44.5)
        sx = fx + fw + 650; sy = 1000
        draw_stamp(out, t, 44.64, 'FAIL', sx, sy, 300, -10, BROWN)
        strike(out, t, 44.85, sx - 380, sy + 120, sx + 380, sy - 150, LILD, 26)
    if 53.66 <= t < 55.16:
        fx, fy, fw, fh = face(52.9); lx = fx + fw + 170; ly = 760
        pop_draw(out, t, 53.66, 'lose years', 'anton', 280, LD, lx, ly, 'smash')
        strike(out, t, 54.30, lx - 20, ly + 175, lx + wlen('lose years', 'anton', 280) + 20, ly + 140, BROWN, 24)
    draw_timer3(out, t)
    return out

if MODE == 'test':
    times = [float(x) for x in ARGV[4].split(',')]
    for tt in times:
        fi = int(round(tt * FPS))
        p = reader(fi, 1); buf = p.stdout.read(W * H * 3); p.wait()
        fr = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy()
        o = render_so(fr, fi)
        Image.fromarray(o).resize((1280, 720), Image.LANCZOS).save(f'{OUT}/t_{tt:05.2f}.png')
    print('ok')
else:
    p = reader()
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                            '-i', V, '-map', '0:v', '-map', '1:a', '-c:a', 'copy', '-c:v', 'libx264', '-preset', 'veryfast',
                            '-b:v', '11500k', '-maxrate', '16000k', '-bufsize', '24000k', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', '-shortest', OUT],
                           stdin=subprocess.PIPE)
    fi = 0
    while True:
        buf = p.stdout.read(W * H * 3)
        if len(buf) < W * H * 3: break
        fr = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy()
        enc.stdin.write(np.ascontiguousarray(render_so(fr, fi)).tobytes())
        fi += 1
        if fi % 60 == 0: print('frame', fi, flush=True)
    enc.stdin.close(); enc.wait(); print('done', fi)
