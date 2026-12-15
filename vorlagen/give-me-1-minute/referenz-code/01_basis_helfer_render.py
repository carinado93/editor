import sys, os, math, subprocess, functools
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter

V = sys.argv[1]
MODE = sys.argv[2]            # 'test' or 'full'
OUT = sys.argv[3]
W, H, FPS = 3840, 2160, 30
DUR = 65.387
FD = '/home/claude/anx/fonts/'
MASKDIR = '/home/claude/anx/masks/'

CREAM = (244, 238, 228); BROWN = (74, 58, 48); LIL = (205, 191, 224)
LILD = (122, 100, 158); OLIVE = (107, 111, 58)

# ---------------- fonts ----------------
@functools.lru_cache(None)
def font(kind, size):
    if kind == 'anton':
        return ImageFont.truetype(FD + 'Anton-Regular.ttf', size)
    if kind == 'inter':
        f = ImageFont.truetype(FD + 'Inter.ttf', size); f.set_variation_by_axes([32, 750]); return f
    if kind == 'ital':
        f = ImageFont.truetype(FD + 'CormorantItalic.ttf', size); f.set_variation_by_axes([600]); return f
    if kind == 'serif':
        f = ImageFont.truetype(FD + 'Cormorant.ttf', size); f.set_variation_by_axes([600]); return f

# ---------------- text rendering ----------------
@functools.lru_cache(4000)
def rich(lines, glow=None, align='left', lh=1.15, spacing=0):
    """lines: tuple of lines; each line tuple of (text, kind, size, color). returns RGBA PIL"""
    # measure
    metr = []
    for ln in lines:
        wsum = 0; hmax = 0; asc = 0
        for (tx, k, s, c) in ln:
            f = font(k, s)
            wsum += f.getlength(tx) + spacing * len(tx)
            a, d = f.getmetrics(); hmax = max(hmax, int(s * lh)); asc = max(asc, a)
        metr.append((wsum, hmax, asc))
    pad = 80
    Wt = int(max([m[0] for m in metr] + [1])) + 2 * pad
    Ht = int(sum(m[1] for m in metr)) + 2 * pad
    img = Image.new('RGBA', (Wt, Ht), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = pad
    for ln, (wsum, hmax, asc) in zip(lines, metr):
        x = pad if align == 'left' else pad + (Wt - 2 * pad - wsum) / 2
        for (tx, k, s, c) in ln:
            f = font(k, s); a, _ = f.getmetrics()
            base = y + asc
            if spacing:
                for ch in tx:
                    d.text((x, base), ch, font=f, fill=c + (255,), anchor='ls'); x += f.getlength(ch) + spacing
            else:
                d.text((x, base), tx, font=f, fill=c + (255,), anchor='ls'); x += f.getlength(tx)
        y += hmax
    if glow:
        col, rad, strength = glow
        al = img.split()[3]
        g = al.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(rad))
        g = g.point(lambda v: min(255, int(v * strength)))
        gl = Image.new('RGBA', img.size, col + (0,)); gl.putalpha(g)
        gl.alpha_composite(img); img = gl
    return img

def blend(dst, rgba, x, y, op=1.0):
    """alpha blend PIL RGBA (or np RGBA) onto numpy RGB dst at x,y (top-left)."""
    a = np.asarray(rgba) if not isinstance(rgba, np.ndarray) else rgba
    h, w = a.shape[:2]
    x, y = int(round(x)), int(round(y))
    x0, y0 = max(0, x), max(0, y); x1, y1 = min(dst.shape[1], x + w), min(dst.shape[0], y + h)
    if x1 <= x0 or y1 <= y0 or op <= 0: return
    s = a[y0 - y:y1 - y, x0 - x:x1 - x].astype(np.float32)
    al = s[..., 3:4] / 255.0 * op
    reg = dst[y0:y1, x0:x1].astype(np.float32)
    dst[y0:y1, x0:x1] = (reg * (1 - al) + s[..., :3] * al).astype(np.uint8)

def ease(u):
    u = min(1, max(0, u)); return 1 - (1 - u) ** 3

GLOW = (CREAM, 22, 1.6)

def L(*parts):  # helper build line
    return tuple(parts)

# ---------------- typewriter ----------------
def tw_lines(lines, n):
    """truncate rich lines to n characters total; returns tuple-of-tuples"""
    out = []; left = n
    for ln in lines:
        nl = []
        for (tx, k, s, c) in ln:
            if left <= 0: break
            take = tx[:left]; left -= len(take)
            nl.append((take, k, s, c))
        out.append(tuple(nl) if nl else ((' ', ln[0][1], ln[0][2], ln[0][3]),))
        if left <= 0: break
    return tuple(out)

def total_chars(lines):
    return sum(len(tx) for ln in lines for (tx, k, s, c) in ln)

def draw_typewriter(fr, t, it):
    t0, t1, x, y, lines = it['t0'], it['t1'], it['x'], it['y'], it['lines']
    if not (t0 <= t < t1): return
    n = total_chars(lines)
    tdur = it.get('type', min(0.8 * (t1 - t0), n * 0.045))
    k = max(1, int(n * min(1, (t - t0) / max(tdur, 1e-3)) + 0.999))
    sub = tw_lines(lines, k)
    img = rich(sub, glow=GLOW)
    blend(fr, img, x - 80, y - 80)
    # cursor
    if it.get('cursor', True) and (int((t - t0) * 2.4) % 2 == 0 or k < n):
        lastln = sub[-1]; s = lastln[-1][2]
        wlast = sum(font(kk, ss).getlength(tx) for (tx, kk, ss, cc) in lastln)
        lh = sum(int(max(p[2] for p in ln) * 1.15) for ln in sub[:-1])
        cx = x + wlast + 12; cy = y + lh + int(s * 0.12)
        cv2.rectangle(fr, (int(cx), int(cy)), (int(cx + max(8, s * 0.07)), int(cy + s * 1.0)), LILD[::-1][::-1], -1)

# ---------------- stack (ascending words) ----------------
def draw_stack(fr, t, st):
    if not (st['t0'] <= t < st['t1']): return
    x = st['x']; ybot = st['ybot']
    shown = [ln for ln in st['lines'] if t >= ln[0]]
    y = ybot
    for i, (ta, line) in enumerate(shown):
        img = rich((line,), glow=GLOW)
        hh = img.size[1] - 160
        y -= hh + st.get('gap', 10)
        u = ease((t - ta) / 0.2)
        op = u * (1.0 if i == len(shown) - 1 else 0.88)
        blend(fr, img, x - 80, y - 80 + (1 - u) * 60, op)

# ---------------- giant text behind ----------------
@functools.lru_cache(64)
def giant_img(text, size, color, maxw):
    f = font('anton', size)
    w = f.getlength(text)
    if w > maxw:
        size = int(size * maxw / w); f = font('anton', size)
    return rich(((( text, 'anton', size, color),),), lh=1.02)

def mask_for(fi):
    p = MASKDIR + 'm_%05d.png' % fi
    if not os.path.exists(p):
        for d in (1, -1, 2, -2):
            q = MASKDIR + 'm_%05d.png' % (fi + d)
            if os.path.exists(q): p = q; break
        else:
            return None
    m = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
    m = cv2.resize(m, (W, H), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0
    m = np.clip((m - 0.35) / 0.35, 0, 1)
    return m[..., None]

HEADR = {}
def head_right(g, fi):
    key = id(g)
    if key not in HEADR:
        f0 = int(round(g['t0'] * FPS)); f1 = int(round(g['t1'] * FPS))
        vals = []
        for f in range(f0, f1, 3):
            m = mask_for(f)
            if m is None: continue
            band = m[150:1250:4, ::4, 0] > 0.5
            cols = np.where(band.any(axis=0))[0] * 4
            if len(cols): vals.append(np.percentile(cols, 98))
        HEADR[key] = int(max(vals)) if vals else 2000
    return HEADR[key]

@functools.lru_cache(64)
def giant_block(text, size, color, maxw):
    lines = []
    for ln in text.split('\n'):
        f = font('anton', size); w = f.getlength(ln); sz = size
        if w > maxw: sz = int(size * maxw / w)
        lines.append(((ln, 'anton', sz, color),))
    return rich(tuple(lines), lh=0.98)

def draw_behind(fr, orig, t, fi, gs):
    act = [g for g in gs if g['t0'] <= t < g['t1']]
    if not act: return
    m = mask_for(fi)
    comp = fr.copy(); smalls = []
    for g in act:
        txt = g['text'](t) if callable(g['text']) else g['text']
        if not txt: continue
        u = 1.0 if g['t0'] == 0 else ease((t - g['t0']) / 0.18)
        sc = g.get('scale', lambda t: 1.0)(t) * (1.12 - 0.12 * u)
        left = head_right(g, fi) - g.get('overlap', 70)
        maxw = W - 110 - left
        full = g.get('full', txt)
        ref = giant_block(full, int(g['size']), g['color'], maxw)
        img = giant_block(txt, int(g['size']), g['color'], maxw) if txt != full else ref
        # use ref sizes for partial reveal: render partial by cropping width proportion is messy; just draw img
        if abs(sc - 1) > 0.003:
            img = img.resize((int(img.size[0] * sc), int(img.size[1] * sc)), Image.BILINEAR)
        x = left - 80 * sc; y = g['cy'] - ref.size[1] * sc / 2
        blend(comp, img, x, y, u)
        if g.get('small'):
            st = g['small']; ss = g.get('small_size', 200)
            simg = rich(tuple(((ln, 'ital', ss, BROWN),) for ln in st.split('\n')), glow=GLOW)
            smalls.append((simg, left - 60, y + 80 - simg.size[1] + 120, u))
    if m is not None:
        fr[:] = (comp.astype(np.float32) * (1 - m) + orig.astype(np.float32) * m).astype(np.uint8)
    else:
        fr[:] = comp
    for (simg, sx, sy, su) in smalls: blend(fr, simg, sx, sy, su)

# ---------------- cutaway background ----------------
def make_topo():
    rng = np.random.default_rng(7)
    w, h = 960, 540
    n = rng.normal(size=(h, w)).astype(np.float32)
    f = cv2.GaussianBlur(n, (0, 0), 70)
    f += 0.5 * cv2.GaussianBlur(rng.normal(size=(h, w)).astype(np.float32), (0, 0), 30)
    f = (f - f.min()) / (f.max() - f.min())
    big = cv2.resize(f, (W, H), interpolation=cv2.INTER_CUBIC)
    g = (big * 16) % 1.0
    dist = np.minimum(g, 1 - g)
    gy, gx = np.gradient(big * 16)
    gm = np.sqrt(gx ** 2 + gy ** 2) + 1e-6
    line = np.clip(1 - (dist / gm) / 1.6, 0, 1)
    bg = np.zeros((H, W, 3), np.float32); bg[:] = BROWN
    yy, xx = np.mgrid[0:H, 0:W]
    r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
    vig = np.clip(1 - 0.35 * r ** 2, 0.55, 1)[..., None]
    bg = bg * vig
    bg = bg * (1 - 0.16 * line[..., None]) + np.array(CREAM, np.float32) * 0.16 * line[..., None]
    return bg.astype(np.uint8)

# ---------------- timer badge ----------------
@functools.lru_cache(128)
def badge(sec):
    bw, bh = 720, 300
    img = Image.new('RGBA', (bw + 80, bh + 80), (0, 0, 0, 0))
    sh = Image.new('RGBA', img.size, (0, 0, 0, 0)); ds = ImageDraw.Draw(sh)
    ds.rounded_rectangle((40, 50, 40 + bw, 50 + bh), 46, fill=(40, 30, 25, 110))
    sh = sh.filter(ImageFilter.GaussianBlur(18))
    img.alpha_composite(sh)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((40, 40, 40 + bw, 40 + bh), 46, fill=CREAM + (240,))
    d.rounded_rectangle((40, 40, 40 + bw, 40 + bh), 46, outline=LIL + (255,), width=6)
    d.text((90, 112), 'give me 1 minute…', font=font('inter', 56), fill=BROWN + (255,), anchor='ls')
    d.line((90, 140, 300, 140), fill=OLIVE + (255,), width=4)
    d.text((90, 280), 'I got', font=font('ital', 96), fill=BROWN + (255,), anchor='ls')
    d.text((300, 290), f'{sec} sec', font=font('anton', 150), fill=LILD + (255,), anchor='ls')
    return np.asarray(img)

# ---------------- camera ----------------
PUNCH = [  # t0,t1,zoom,cx,cy
    (3.20, 4.03, 1.14, 2000, 950), (13.00, 14.07, 1.18, 2000, 950),
    (23.37, 26.63, 1.10, 2000, 950), (36.10, 37.43, 1.14, 2000, 950),
    (37.43, 38.77, 1.25, 2000, 950), (46.50, 48.00, 1.16, 2000, 950),
    (57.60, 58.87, 1.14, 2000, 950)]

def zoom(fr, z, cx, cy):
    cw, ch = W / z, H / z
    x0 = min(max(0, cx - cw / 2), W - cw); y0 = min(max(0, cy - ch / 2), H - ch)
    M = np.float32([[z, 0, -x0 * z], [0, z, -y0 * z]])
    return cv2.warpAffine(fr, M, (W, H), flags=cv2.INTER_LINEAR)

# ---------------- content ----------------
RX = 2480          # right text column x
S = 118            # body size
def T(tx, col=BROWN, k='inter', s=S): return (tx, k, s, col)

TYPE = [
    dict(t0=3.20, t1=4.03, x=RX, y=820, lines=(L(T("here's the "), T('problem', LILD)),)),
    dict(t0=4.03, t1=6.00, x=RX, y=760, lines=(L(T("you're waiting for")), L(T('your anxiety to leave'))), type=1.5),
    dict(t0=13.00, t1=14.07, x=RX, y=820, lines=(L(T('but it '), T('never', LILD), T(' leaves.')),), type=0.8),
    dict(t0=14.07, t1=15.21, x=RX, y=820, lines=(L(T('so you never start.')),)),
    dict(t0=17.93, t1=20.20, x=RX, y=760, lines=(L(T('because every time')), L(T('you run from it')))),
    dict(t0=20.20, t1=23.37, x=RX, y=700, lines=(L(T('every time you googled')), L(T('your symptoms')), L(T('one more time', LILD))), type=2.6),
    dict(t0=23.37, t1=26.63, x=RX, y=700, lines=(L(T('every time you check')), L(T('your pulse')), L(T('over and over again', LILD))), type=2.7),
    dict(t0=29.10, t1=30.35, x=RX, y=820, lines=(L(T('and next time it will get…')),), type=1.0),
    dict(t0=32.57, t1=34.10, x=RX, y=760, lines=(L(T('stop waiting')), L(T('to feel '), T('ready.', LILD))), type=1.2),
    dict(t0=38.77, t1=41.17, x=RX, y=640, lines=(L(T('go out.')), L(T('put the phone down', LILD)), L(T('instead of googling'))), type=2.0),
    dict(t0=41.17, t1=44.10, x=RX, y=760, lines=(L(T('every time')), L(T('you act '), T('anyway', LILD))), type=1.2),
    dict(t0=44.10, t1=46.50, x=RX, y=760, lines=(L(T('even though your anxiety')), L(T('tells you '), T('not to', LILD))), type=2.0),
    dict(t0=46.50, t1=48.00, x=RX, y=760, lines=(L(T('your brain learns')), L(T('something '), T('new', LILD))), type=1.3),
    dict(t0=49.03, t1=51.40, x=150, y=1180, lines=(L(T('and then the anxiety', BROWN, 'ital', 140)), L(T('will get ', BROWN, 'ital', 140), T('quieter', LILD, 'ital', 140))), type=1.9),
    dict(t0=52.60, t1=55.79, x=RX, y=640, lines=(L(T('watching your life')), L(T('through the window')), L(T('should '), T('terrify', LILD), T(' you.'))), type=2.9),
    dict(t0=57.60, t1=58.87, x=RX, y=760, lines=(L(T('you just need to take')), L(T('the '), T('next step.', LILD))), type=1.1),
    dict(t0=62.97, t1=DUR + 1, x=RX, y=760, lines=(L(T("and that's where", BROWN, 'ital', 210)), L(T('your ', BROWN, 'ital', 210), T('life starts', LILD, 'ital', 210))), type=1.9),
]

STACKS = [
    dict(t0=6.00, t1=12.42, x=RX, ybot=1450, gap=6, lines=[
        (6.00, L(T('before you start', s=92))),
        (6.93, L(T('before you apply', s=104))),
        (7.80, L(T('before you speak up', s=116))),
        (9.01, L(T('before you go out', s=128))),
        (10.03, L(T('before you trust', s=140), T(' your body', LILD, s=140))),
        (11.70, L(T('before you…', s=152)))]),
    dict(t0=36.10, t1=38.77, x=RX, ybot=1350, gap=10, lines=[
        (36.57, L(T('shaking hands', s=120))),
        (37.43, L(T('racing heart', s=140))),
        (38.13, L(T('do it ', s=170), T('anyway', LILD, s=170)))]),
    dict(t0=58.87, t1=61.25, x=RX, ybot=1350, gap=10, lines=[
        (58.87, L(T('anxious.', s=130))),
        (59.54, L(T('not ready.', s=150))),
        (60.30, L(T('try ', s=180), T('anyway.', LILD, s=180)))]),
]

MAXW = W - 110 - RX
def fit(lines):
    wmax = max(sum(font(k, sz).getlength(tx) for (tx, k, sz, c) in ln) for ln in lines)
    if wmax <= MAXW: return lines
    f = MAXW / wmax
    return tuple(tuple((tx, k, int(sz * f), c) for (tx, k, sz, c) in ln) for ln in lines)
for it in TYPE: it['lines'] = fit(it['lines'])
for st in STACKS: st['lines'] = [(ta, fit((ln,))[0]) for ta, ln in st['lines']]

GCX, GCY = 1920, 720
BEHIND = [
    dict(t0=0.00, t1=1.17, text='1 MINUTE', size=900, color=LILD, cy=760, small='give me', small_size=230),
    dict(t0=1.17, t1=3.20, text='ANXIETY', size=900, color=BROWN, cy=800, small='and I will change\nyour perception about', small_size=150),
    dict(t0=12.42, t1=13.00, text='LIVE', size=1000, color=LILD, cy=760, small='before you', small_size=200),
    dict(t0=30.35, t1=30.77, text='LOUDER', size=900, color=BROWN, cy=760, scale=lambda t: 1 + 0.3 * (t - 30.35)),
    dict(t0=48.00, t1=51.40, text=lambda t: 'I' if t < 48.13 else ('I SURVIVED' if t < 48.71 else 'I SURVIVED\nTHAT'), full='I SURVIVED\nTHAT', size=700, color=BROWN, cy=820),
    dict(t0=61.25, t1=62.97, text=lambda t: '' if t < 61.85 else ('ALREADY' if t < 62.54 else 'ALREADY\nBRAVE'), full='ALREADY\nBRAVE', size=720, color=LILD, cy=900, small="you're", small_size=200),
]

# cutaways: list of (t0,t1,draw_fn)
def ct(lines, glow=None, align='center'):
    return rich(lines, glow=glow, align=align)

def cut_C(fr, t):  # 15.21-17.93 Anxiety isn't -> flip -> WAITING is
    g1 = ct((L(('Anxiety ', 'ital', 330, CREAM), ("isn't", 'anton', 300, CREAM)),))
    # underline under "isn't"
    if t < 17.20:
        u1 = ease((t - 15.21) / 0.2)
        x = W / 2 - g1.size[0] / 2; y = H / 2 - g1.size[1] / 2 - 120
        if t < 15.69:
            g = ct((L(('Anxiety ', 'ital', 330, CREAM), ("isn't", 'anton', 300, (74, 58, 48))),))
            blend(fr, g, x, y + (1 - u1) * 40, u1)
        else:
            blend(fr, g1, x, y)
            wis = font('anton', 300).getlength("isn't"); wan = font('ital', 330).getlength('Anxiety ')
            ux0 = x + 80 + wan; prog = ease((t - 15.75) / 0.25)
            cv2.rectangle(fr, (int(ux0), int(y + 80 + 400)), (int(ux0 + wis * prog), int(y + 80 + 425)), LIL[::-1][::-1], -1)
        if t >= 16.05:
            sub = ct((L(("what's stopping you", 'inter', 150, CREAM)),))
            u = ease((t - 16.05) / 0.2)
            blend(fr, sub, W / 2 - sub.size[0] / 2, y + g1.size[1] - 60 + (1 - u) * 30, u)
    else:
        # flip group to vertical at left
        u = ease((t - 17.20) / 0.25)
        grp = ct((L(('Anxiety ', 'ital', 330, CREAM), ("isn't", 'anton', 300, CREAM)), L(("what's stopping you", 'inter', 150, CREAM))))
        ang = 90 * u
        sc = 1 - 0.45 * u
        g = grp.resize((int(grp.size[0] * sc), int(grp.size[1] * sc)), Image.BILINEAR).rotate(ang, expand=True, resample=Image.BILINEAR)
        cx = W / 2 + (420 - W / 2) * u; cy = H / 2
        blend(fr, g, cx - g.size[0] / 2, cy - g.size[1] / 2, 1 - 0.3 * u)
        if t >= 17.30:
            v = ease((t - 17.30) / 0.2)
            w1 = ct((L(('WAITING', 'anton', 520, LIL)),))
            blend(fr, w1, 1050 - 80, 620 + (1 - v) * 50, v)
            if t >= 17.73:
                v2 = ease((t - 17.73) / 0.15)
                w2 = ct((L(('is.', 'ital', 420, CREAM)),))
                blend(fr, w2, 1050 + w1.size[0] - 120, 840, v2)
                cv2.rectangle(fr, (1060, 1300), (int(1060 + (w1.size[0] - 160) * v2), 1325), LIL[::-1][::-1], -1)

def cut_J(words):
    def f(fr, t):
        parts = [(ta, p) for ta, p in words if t >= ta]
        line = tuple(p for _, p in parts)
        img = ct((line,))
        u = ease((t - parts[-1][0]) / 0.15)
        blend(fr, img, W / 2 - img.size[0] / 2, H / 2 - img.size[1] / 2)
    return f

def cut_scared(fr, t):
    top = ct((L(('do it anyway', 'inter', 150, CREAM)),))
    if t < 35.14:
        u = ease((t - 34.10) / 0.2)
        blend(fr, top, W / 2 - top.size[0] / 2, H / 2 - top.size[1] / 2 + (1 - u) * 40, u); return
    letters = 'SCARED'
    if t < 35.62:
        blend(fr, top, W / 2 - top.size[0] / 2, 520, 0.55)
        n = min(6, 1 + int((t - 35.14) / 0.075))
        sp = 560; x0 = W / 2 - sp * 2.5
        for i in range(n):
            li = ct((L((letters[i], 'anton', 520, CREAM)),))
            blend(fr, li, x0 + i * sp - li.size[0] / 2, H / 2 - li.size[1] / 2 + 60)
        return
    u = ease((t - 35.62) / 0.22)
    sp = 560 * (1 - u) + 0.0
    big = ct((L(('SCARED', 'anton', 620, LIL)),))
    if u < 1:
        x0 = W / 2 - sp * 2.5
        for i in range(6):
            li = ct((L((letters[i], 'anton', int(520 + 100 * u), CREAM if u < 0.6 else LIL)),))
            # target position inside word
            f = font('anton', 620); wt = f.getlength('SCARED')
            tx = W / 2 - wt / 2 + f.getlength(letters[:i]) + f.getlength(letters[i]) / 2
            px = (x0 + i * 560) * (1 - u) + tx * u
            blend(fr, li, px - li.size[0] / 2, H / 2 - li.size[1] / 2 + 60)
    else:
        blend(fr, big, W / 2 - big.size[0] / 2, H / 2 - big.size[1] / 2 + 60)
    it = ct((L(('do it', 'ital', 300, CREAM)),))
    blend(fr, it, W / 2 - it.size[0] / 2, 330, u)

CUTS = [
    (15.21, 17.93, cut_C),
    (30.77, 32.57, cut_J([(30.77, ('so here is the ', 'inter', 170, CREAM)), (31.83, ('simple ', 'ital', 420, CREAM)), (32.32, ('FIX', 'anton', 420, LIL))])),
    (34.10, 36.10, cut_scared),
    (51.40, 52.60, cut_J([(51.40, ('If ', 'ital', 360, CREAM)), (51.57, ('anxiety ', 'ital', 360, CREAM)), (52.03, ('scares you,', 'anton', 330, LIL))])),
    (55.79, 57.60, cut_J([(55.79, ("You don't need to ", 'inter', 170, CREAM)), (56.95, ('feel ', 'ital', 440, CREAM)), (57.28, ('BRAVE', 'anton', 420, LIL))])),
]

TOPO = None

def render(fr, fi):
    global TOPO
    t = fi / FPS
    orig = fr
    # cutaway?
    for (a, b, fn) in CUTS:
        if a <= t < b:
            if TOPO is None: TOPO = make_topo()
            out = TOPO.copy()
            fn(out, t)
            draw_timer(out, t)
            return out
    # camera
    out = fr
    for (a, b, z, cx, cy) in PUNCH:
        if a <= t < b:
            out = zoom(fr, z, cx, cy); break
    # zoom blur segment
    if 26.63 <= t < 29.10:
        u = (t - 26.63) / (29.10 - 26.63)
        z = 1 + 0.18 * ease(u)
        out = zoom(fr, z, 1650, 760)
        bl = ease((t - 27.6) / 0.35) if t >= 27.6 else 0
        if bl > 0:
            small = cv2.resize(out, (W // 8, H // 8), interpolation=cv2.INTER_AREA)
            small = cv2.GaussianBlur(small, (0, 0), 6 * bl + 0.1)
            bb = cv2.resize(small, (W, H), interpolation=cv2.INTER_LINEAR)
            out = (out.astype(np.float32) * (1 - bl) + bb.astype(np.float32) * bl * 0.92 + 255 * 0.08 * bl).astype(np.uint8)
        else:
            out = out.copy()
        a1 = ct((L(('your brain learns', 'ital', 200, BROWN)),), glow=GLOW)
        blend(out, a1, W / 2 - a1.size[0] / 2, 560, ease((t - 26.63) / 0.25))
        if t >= 27.90:
            v = ease((t - 27.90) / 0.3)
            a2 = ct((L(('this is ', 'inter', 230, BROWN), ('dangerous', 'inter', 230, LILD)),), glow=GLOW)
            blend(out, a2, W / 2 - a2.size[0] / 2, 900 + (1 - v) * 40, 0.9 * v)
        draw_timer(out, t)
        return out
    out = out.copy() if out is fr else out
    draw_behind(out, orig if out is not orig else orig.copy(), t, fi, BEHIND)
    for st in STACKS: draw_stack(out, t, st)
    for it in TYPE: draw_typewriter(out, t, it)
    draw_timer(out, t)
    return out

def draw_timer(out, t):
    if t < 3.2: return
    sec = max(0, math.ceil(60 - (t - 3.2) - 1e-6))
    b = badge(sec)
    u = ease((t - 3.2) / 0.3)
    x = W - b.shape[1] - 70 + (1 - u) * 500; y = H - b.shape[0] - 70
    blend(out, b, x, y, u)

def reader(start_frame=0, n=None):
    args = ['ffmpeg', '-v', 'error']
    if start_frame: args += ['-ss', f'{start_frame / FPS:.4f}']
    args += ['-i', V]
    if n: args += ['-frames:v', str(n)]
    args += ['-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    return subprocess.Popen(args, stdout=subprocess.PIPE, bufsize=W * H * 3 * 2)

if MODE == 'test':
    times = [float(x) for x in sys.argv[4].split(',')]
    for tt in times:
        fi = int(round(tt * FPS))
        p = reader(fi, 1); buf = p.stdout.read(W * H * 3); p.wait()
        fr = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy()
        o = render(fr, fi)
        Image.fromarray(o).resize((1280, 720), Image.LANCZOS).save(f'{OUT}/test_{tt:05.2f}.png')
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
        o = render(fr, fi)
        enc.stdin.write(np.ascontiguousarray(o).tobytes())
        fi += 1
        if fi % 60 == 0: print('frame', fi, flush=True)
    enc.stdin.close(); enc.wait(); print('done', fi)
