import sys, json, math, subprocess, functools
import numpy as np, cv2
from PIL import Image, ImageFilter, ImageDraw
ARGV = list(sys.argv)
_src = open('/home/claude/anx/scripts/render.py').read()
exec(_src[:_src.index("if MODE == 'test':")])
V, MODE, OUT = ARGV[1], ARGV[2], ARGV[3]

# ---------------- face track ----------------
_F = np.array(json.load(open('/home/claude/anx/faces.json')), np.float32)
def face(t):
    sel = _F[np.abs(_F[:, 0] - t) <= 0.5]
    if len(sel) == 0: sel = _F[[np.argmin(np.abs(_F[:, 0] - t))]]
    x, y, w, h = np.median(sel[:, 1:], axis=0)
    return float(x), float(y), float(w), float(h)

def face_center(t):
    x, y, w, h = face(t); return x + w / 2, y + h / 2

# ---------------- word image cache ----------------
@functools.lru_cache(3000)
def word_img(text, kind, size, color, blur=0, glow=True):
    img = rich((((text, kind, size, color),),), glow=GLOW if glow else None)
    if blur: img = img.filter(ImageFilter.GaussianBlur(blur))
    return img

def wlen(text, kind, size): return font(kind, size).getlength(text)

def pop_draw(fr, t, ta, text, kind, size, color, x, y, style='blur', op=1.0, glow=True):
    """draw word with its top-left text origin at x,y (excluding pad). appear anim from ta."""
    if t < ta: return
    u = min(1, (t - ta) / 0.16)
    if style == 'blur':
        b = int(round((1 - u) * 14 / 2)) * 2
        img = word_img(text, kind, size, color, b, glow)
        blend(fr, img, x - 80, y - 80 + (1 - ease(u)) * 25, op * ease(u))
    elif style == 'drop':
        img = word_img(text, kind, size, color, 0, glow)
        blend(fr, img, x - 80, y - 80 - (1 - ease(u)) * 120, op * ease(u))
    elif style == 'rise':
        img = word_img(text, kind, size, color, 0, glow)
        blend(fr, img, x - 80, y - 80 + (1 - ease(u)) * 140, op * ease(u))
    elif style == 'smash':
        uu = min(1, (t - ta) / 0.12)
        sc = 1.9 - 0.9 * ease(uu)
        img = word_img(text, kind, size, color, 0, glow)
        if abs(sc - 1) > 0.01:
            img = img.resize((int(img.size[0] * sc), int(img.size[1] * sc)), Image.BILINEAR)
        w0, h0 = word_img(text, kind, size, color, 0, glow).size
        cx, cy = x - 80 + w0 / 2, y - 80 + h0 / 2
        blend(fr, img, cx - img.size[0] / 2, cy - img.size[1] / 2, op * min(1, uu * 2))
    else:
        img = word_img(text, kind, size, color, 0, glow)
        blend(fr, img, x - 80, y - 80, op)

# ---------------- word-pop blocks ----------------
SP = 0.28  # space factor
def layout(words, maxw, align):
    """words: list of (t, text, kind, size, color[, style]). '\n' text forces break. returns list of (word, x, y) relative, block w,h"""
    lines = [[]]; cur = 0
    for wd in words:
        if wd[1] == '\n': lines.append([]); cur = 0; continue
        w = wlen(wd[1], wd[2], wd[3]); sp = wd[3] * SP
        if lines[-1] and cur + sp + w > maxw:
            lines.append([]); cur = 0
        if lines[-1]: cur += sp
        lines[-1].append((wd, cur)); cur += w
    out = []; y = 0; bw = 0
    for ln in lines:
        if not ln: continue
        lw = ln[-1][1] + wlen(ln[-1][0][1], ln[-1][0][2], ln[-1][0][3])
        lh = max(wd[3] for wd, _ in ln) * 1.12
        asc = max(wd[3] for wd, _ in ln)
        bw = max(bw, lw)
        for wd, x in ln:
            xo = x if align == 'left' else (x + (maxw - lw) if align == 'right' else x + (maxw - lw) / 2)
            out.append((wd, xo, y + (asc - wd[3]) * 0.85))
        y += lh
    return out, bw, y

def draw_wp(fr, t, b):
    if not (b['t0'] <= t < b['t1']): return
    if 'anchor_cache' not in b:
        fx, fy, fw, fh = face(b['t0'] + 0.3)
        anc = b['anchor']
        if anc == 'left':
            x1 = fx - b.get('gap', 170); maxw = x1 - 60; x0 = 60; al = 'right'
        elif anc == 'right':
            x0 = fx + fw + b.get('gap', 170); maxw = W - 130 - x0; al = 'left'
        elif anc == 'low':
            maxw = min(b.get('maxw', 2600), 2900); x0 = b.get('cx', 2330) - maxw / 2; al = 'center'
        else:
            x0, maxw, al = b['x'], b.get('maxw', 1500), b.get('align', 'left')
        lay, bw, bh = layout(b['words'], maxw, al)
        y0 = b['y'] if 'y' in b else (fy + fh * 0.42 - bh / 2)
        b['anchor_cache'] = (x0, y0, lay)
    x0, y0, lay = b['anchor_cache']
    fade = 1.0
    if 'fade_out' in b and t > b['t1'] - b['fade_out']:
        fade = max(0, (b['t1'] - t) / b['fade_out'])
    for (wd, x, y) in lay:
        style = wd[5] if len(wd) > 5 else b.get('style', 'blur')
        op = wd[6] if len(wd) > 6 else 1.0
        pop_draw(fr, t, wd[0], wd[1], wd[2], wd[3], wd[4], x0 + x, y0 + y, style, fade * op)

# ---------------- stacks top-left ----------------
def draw_stack_tl(fr, t, s):
    if not (s['t0'] <= t < s['t1']): return
    if 'x1' not in s:
        fx, fy, fw, fh = face(s['t0'] + 0.3); cx = fx + fw / 2
        zmax = max([z for (a, b, z) in PUNCH2 if a < s['t1'] and b > s['t0']] + [1.0])
        s['x1'] = cx - (fw / 2 + 60) * zmax - 200
    x1 = s['x1']
    y = s.get('y', 420)
    for (ta, parts) in s['lines']:
        lw = sum(wlen(tx, k, sz) for tx, k, sz, c in parts) + sum(p[2] * SP for p in parts[1:])
        if lw > x1 - 130:
            fct = (x1 - 130) / lw
            parts = [(tx, k, int(sz * fct), c) for tx, k, sz, c in parts]; lw = x1 - 130
        sz0 = parts[0][2]
        if t >= ta:
            u = ease((t - ta) / 0.22)
            xx = max(130, x1 - lw)
            xx -= (1 - u) * 80
            cx = xx
            for i, (tx, k, sz, c) in enumerate(parts):
                b = int(round((1 - u) * 12 / 2)) * 2
                img = word_img(tx, k, sz, c, b)
                blend(fr, img, cx - 80, y - 80, u)
                cx += wlen(tx, k, sz) + sz * SP
        y += sz0 * 1.18

# ---------------- stairs ----------------
def draw_stairs(fr, t, s):
    if not (s['t0'] <= t < s['t1']): return
    fade = 1.0 if t < s['t1'] - 0.12 else max(0, (s['t1'] - t) / 0.12)
    sz = 118; sw = 175; y0, dy = s['y0'], s['dy']
    lastw = wlen(s['steps'][-1][1], 'inter', sz)
    x0 = W - 120 - lastw - (len(s['steps']) - 1) * sw
    if t >= s['hdr'][0]:
        u = ease((t - s['hdr'][0]) / 0.25)
        img = word_img(s['hdr'][1], 'ital', 210, BROWN)
        blend(fr, img, x0 + 300 - 80, s['hdr'][3] - 80, u * fade)
    steps = s['steps']
    shown = [i for i, (ta, _) in enumerate(steps) if t >= ta]
    for i in shown:
        ta, label = steps[i]
        u = ease((t - ta) / 0.18)
        x = x0 + i * sw; y = y0 - i * dy
        lw = wlen(label, 'inter', sz) + 30
        if i > 0:
            yp = y0 - (i - 1) * dy
            cv2.line(fr, (int(x), int(yp)), (int(x), int(yp - (yp - y) * u)), LILD, 10)
        cv2.line(fr, (int(x), int(y)), (int(x + lw * u), int(y)), LILD, 10)
        img = word_img(label, 'inter', sz, LILD if i == shown[-1] else BROWN)
        blend(fr, img, x + 18 - 80, y - sz * 1.12 - 80 + (1 - u) * 30, u * fade)

# ---------------- giant behind (word reveal on fixed layout) ----------------
@functools.lru_cache(64)
def giant_layout(full, size, mode):
    maxw = W - 260
    f = font('anton', size); w = f.getlength(full); sz = size
    if w > maxw: sz = int(size * maxw / w)
    f = font('anton', sz)
    words = full.split(' '); sp = f.getlength(' ')
    tot = f.getlength(full)
    x = (W - tot) / 2; out = []
    for wd in words:
        out.append((wd, x)); x += f.getlength(wd) + sp
    return sz, out

def draw_giants(fr, orig, t, fi, gs):
    act = [g for g in gs if g['t0'] <= t < g['t1']]
    if not act: return
    m = mask_for(fi)
    comp = fr.copy(); fronts = []
    for g in act:
        sz, lay = giant_layout(g['full'], g['size'], g.get('mode', 'full'))
        sc = g.get('scale', lambda t: 1.0)(t)
        for (wd, x), ta in zip(lay, g['times']):
            if t < ta: continue
            u = 1.0 if ta == 0 else ease((t - ta) / 0.14)
            s2 = sc * (1.10 - 0.10 * u)
            img = word_img(wd, 'anton', sz, g['color'], 0, False)
            if abs(s2 - 1) > 0.004:
                img = img.resize((int(img.size[0] * s2), int(img.size[1] * s2)), Image.BILINEAR)
            if g.get('mode') == 'bottom':
                cy = H + 30 - sz * 0.62 * s2
            else:
                cy = g.get('cy', 760)
            # x relative to center for scale
            cxw = x + wlen(wd, 'anton', sz) / 2
            cxw = W / 2 + (cxw - W / 2) * sc + g.get('dx', 0)
            blend(comp, img, cxw - img.size[0] / 2, cy - img.size[1] / 2, u)
    if m is not None:
        fr[:] = (comp.astype(np.float32) * (1 - m) + orig.astype(np.float32) * m).astype(np.uint8)
    else:
        fr[:] = comp

# ---------------- typewriter lower center ----------------
def draw_tw(fr, t, it):
    if not (it['t0'] <= t < it['t1']): return
    y = it.get('y', 1500); size = it.get('size', 112)
    for (ta, tdur, text) in it['lines']:
        if t < ta: y += size * 1.2; continue
        n = len(text); k = max(1, int(n * min(1, (t - ta) / tdur) + 0.999))
        sub = text[:k]
        fw = wlen(text, 'inter', size); x = 2330 - fw / 2
        img = word_img(sub, 'inter', size, BROWN)
        blend(fr, img, x - 80, y - 80)
        last = (ta == max(l[0] for l in it['lines'] if t >= l[0]))
        if last and (k < n or int((t - ta) * 2.4) % 2 == 0):
            cx = x + wlen(sub, 'inter', size) + 14
            cv2.rectangle(fr, (int(cx), int(y + size * 0.1)), (int(cx + 10), int(y + size * 1.05)), LILD, -1)
        y += size * 1.2

# ---------------- blur push-in ----------------
def zoom_about(fr, z, px, py):
    M = np.float32([[z, 0, px - z * px], [0, z, py - z * py]])
    return cv2.warpAffine(fr, M, (W, H), flags=cv2.INTER_LINEAR)

def blurry(fr, amt):
    if amt <= 0: return fr
    small = cv2.resize(fr, (W // 8, H // 8), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), 5 * amt + 0.1)
    bb = cv2.resize(small, (W, H), interpolation=cv2.INTER_LINEAR)
    return (fr.astype(np.float32) * (1 - amt) + bb.astype(np.float32) * amt * 0.9 + 255 * 0.1 * amt).astype(np.uint8)

# ---------------- waiting flip cutaway ----------------
def cut_wait(fr, t):
    A = 4.40
    FL = 4.95
    if t < FL:
        u1 = ease((t - A) / 0.18)
        g = ct((L(("You're ", 'ital', 330, CREAM), ('waiting', 'anton', 300, CREAM if t >= 4.52 else BROWN)),))
        x = W / 2 - g.size[0] / 2; y = H / 2 - g.size[1] / 2 - 60
        blend(fr, g, x, y + (1 - u1) * 40, u1)
        if t >= 4.52:
            wa = font('ital', 330).getlength("You're "); ww = font('anton', 300).getlength('waiting')
            pr = ease((t - 4.56) / 0.2); ux0 = x + 80 + wa
            cv2.rectangle(fr, (int(ux0), int(y + 80 + 405)), (int(ux0 + ww * pr), int(y + 80 + 432)), LIL, -1)
        return
    u = ease((t - FL) / 0.22)
    grp = ct((L(("You're ", 'ital', 330, CREAM), ('waiting', 'anton', 300, CREAM)),))
    gd = ImageDraw.Draw(grp)
    wa = font('ital', 330).getlength("You're "); ww = font('anton', 300).getlength('waiting')
    gd.rectangle((80 + wa, 80 + 405, 80 + wa + ww, 80 + 432), fill=LIL + (255,))
    sc = 1 - 0.55 * u
    gg = grp.resize((int(grp.size[0] * sc), int(grp.size[1] * sc)), Image.BILINEAR)
    if u < 1: gg = gg.filter(ImageFilter.GaussianBlur(int(10 * math.sin(u * math.pi))))
    gg = gg.rotate(90 * u, expand=True, resample=Image.BILINEAR)
    cx = W / 2 + (330 - W / 2) * u; cy = H / 2 + (560 - H / 2) * u
    blend(fr, gg, cx - gg.size[0] / 2, cy - gg.size[1] / 2)
    if u >= 1: cv2.rectangle(fr, (455, 270), (472, 860), LIL, -1)
    # top line
    x = 540; y = 300
    for ta, wd in [(5.00, 'for'), (5.20, 'your'), (5.40, 'anxiety')]:
        pop_draw(fr, t, ta, wd, 'inter', 230, LIL if wd == 'anxiety' else CREAM, x, y, 'drop', glow=False)
        x += wlen(wd, 'inter', 230) + 230 * SP
    pop_draw(fr, t, 5.61, 'to', 'inter', 160, CREAM, 560, 600, 'drop', glow=False)
    pop_draw(fr, t, 5.75, 'leave', 'ital', 230, CREAM, 560 + wlen('to ', 'inter', 160), 560, 'drop', glow=False)
    # stairs
    steps = [(6.60, 'start', 'inter', 120, CREAM), (7.53, 'apply', 'inter', 120, CREAM), (8.46, 'speak up', 'inter', 120, CREAM),
             (9.67, 'go out', 'inter', 120, CREAM), (10.61, 'trust your body', 'inter', 120, CREAM), (12.42, 'LIVE', 'anton', 300, LIL)]
    x0, y0, dy = 600, 1960, 165
    if t >= 6.0:
        pop_draw(fr, t, 6.0, 'before you…', 'ital', 230, LIL, 1750, 760, 'blur', glow=False)
    xs = [x0]
    for (_, lb, k, sz, c) in steps: xs.append(xs[-1] + wlen(lb, k, sz) + 70)
    shown = [i for i, st in enumerate(steps) if t >= st[0]]
    for i in shown:
        ta, lb, k, sz, c = steps[i]
        uu = ease((t - ta) / 0.2)
        x = xs[i]; yy = y0 - i * dy
        if i > 0:
            yp = y0 - (i - 1) * dy
            cv2.line(fr, (int(x), int(yp)), (int(x), int(yp - (yp - yy) * uu)), LIL, 10)
        cv2.line(fr, (int(x), int(yy)), (int(x + (xs[i + 1] - x) * uu), int(yy)), LIL, 10)
        col = c if i == len(steps) - 1 else (LIL if i == shown[-1] else CREAM)
        pop_draw(fr, t, ta, lb, k, sz, col, x + 22, yy - sz * 1.1, 'rise' if i < len(steps) - 1 else 'smash', glow=False)

# ---------------- timer ----------------
@functools.lru_cache(128)
def pill(sec):
    txt = f'{sec} sec'; f = font('anton', 150)
    bw = int(f.getlength(txt)) + 120; bh = 230
    img = Image.new('RGBA', (bw + 80, bh + 80), (0, 0, 0, 0))
    sh = Image.new('RGBA', img.size, (0, 0, 0, 0)); ds = ImageDraw.Draw(sh)
    ds.rounded_rectangle((40, 50, 40 + bw, 50 + bh), 60, fill=(40, 30, 25, 110))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((40, 40, 40 + bw, 40 + bh), 60, fill=CREAM + (240,), outline=LIL + (255,), width=6)
    d.text((40 + bw / 2, 40 + bh / 2 + 4), txt, font=f, fill=LILD + (255,), anchor='mm')
    return np.asarray(img)

def draw_timer2(out, t):
    if t < 3.2: return
    sec = max(0, math.ceil(60 - (t - 3.2) - 1e-6))
    b = pill(sec); u = ease((t - 3.2) / 0.3)
    blend(out, b, W - b.shape[1] - 70 + (1 - u) * 500, H - b.shape[0] - 70, u)

# ================= TIMELINE =================
B, LD, CR = BROWN, LILD, CREAM
def w(t, tx, k='inter', s=135, c=B, st=None, op=None):
    r = (t, tx, k, s, c)
    if st or op is not None: r = r + (st or 'blur',) + ((op,) if op is not None else ())
    return r

WP = [
    dict(t0=0.0, t1=0.78, anchor='left', words=[w(0.0, 'give', s=170), w(0.32, 'me', s=170)]),
    dict(t0=0.0, t1=0.78, anchor='right', words=[w(0.52, 'one', s=170)]),
    dict(t0=0.78, t1=1.40, anchor='xy', x=230, y=150, maxw=2000, words=[w(0.0, 'give me one', 'ital', 230)]),
    dict(t0=1.40, t1=3.71, anchor='xy', x=230, y=150, maxw=2400, words=[w(1.40, 'and', 'ital', 230), w(1.40, 'I', 'ital', 230), w(1.43, 'will', 'ital', 230)]),
    dict(t0=1.94, t1=3.71, anchor='low', y=1330, maxw=3000, words=[w(1.94, 'your', 'anton', 260), w(2.16, 'perception', 'anton', 260), w(2.64, 'about', 'anton', 260)]),
    dict(t0=3.71, t1=4.40, anchor='low', y=1290, maxw=3000, words=[w(3.71, 'PROBLEM', 'anton', 460, LD, 'smash')]),
    dict(t0=15.21, t1=17.20, anchor='left', words=[w(15.21, 'anxiety'), w(15.69, "isn't", c=LD)]),
    dict(t0=15.21, t1=17.20, anchor='right', words=[w(16.05, "what's"), w(16.48, 'stopping'), w(17.02, 'you')]),
    dict(t0=20.20, t1=24.30, anchor='right', words=[w(20.20, 'every', s=125), w(20.58, 'time', s=125), w(20.90, 'you', s=125), w(21.15, 'googled', s=125), w(21.66, 'your', s=125), w(21.97, 'symptoms', s=125), w(0, '\n'),
                                                  w(22.54, 'ONE', 'anton', 230, LD, 'smash'), w(22.80, 'MORE', 'anton', 230, LD, 'smash'), w(23.11, 'TIME', 'anton', 230, LD, 'smash')]),
    dict(t0=25.42, t1=26.63, anchor='low', cx=1950, y=1640, maxw=2200, words=[w(25.42, 'OVER', 'anton', 230, B, 'rise'), w(25.74, 'AND', 'anton', 230, B, 'rise'), w(25.99, 'OVER', 'anton', 230, B, 'rise'), w(26.31, 'again', 'ital', 240, LD, 'rise')]),
    dict(t0=29.10, t1=31.20, anchor='left', words=[w(29.10, 'and'), w(29.31, 'next'), w(29.57, 'time'), w(29.83, 'it'), w(29.99, 'will'), w(30.10, 'get…')]),
    dict(t0=30.30, t1=31.20, anchor='low', cx=2250, y=1240, maxw=2600, words=[w(30.30, 'LOUDER', 'anton', 520, LD, 'smash')]),
    dict(t0=32.57, t1=34.10, anchor='low', y=1330, maxw=3000, words=[w(33.33, 'to', 'inter', 200), w(33.51, 'feel', 'inter', 200), w(33.80, 'ready.', 'ital', 280, LD, 'drop')]),
    dict(t0=40.15, t1=41.17, anchor='low', cx=2100, y=1680, maxw=2400, words=[w(40.15, 'INSTEAD', 'anton', 220), w(40.58, 'OF', 'anton', 220), w(40.74, 'googling', 'ital', 240, LD)]),
    dict(t0=46.50, t1=48.00, anchor='left', words=[w(46.50, 'your'), w(46.74, 'brain'), w(47.03, 'learns')]),
    dict(t0=46.50, t1=48.00, anchor='right', words=[w(47.37, 'something'), w(47.85, 'new', 'ital', 200, LD)]),
    dict(t0=49.03, t1=51.40, anchor='low', y=1380, maxw=2600, words=[w(49.03, 'and', s=150), w(49.28, 'then', s=150), w(49.60, 'the', s=150), w(49.86, 'anxiety', s=150), w(50.37, 'will', s=150), w(50.69, 'get', s=150), w(50.95, 'quieter', 'ital', 150, LD, 'blur', 0.55)]),
    dict(t0=57.85, t1=61.25, anchor='low', y=1420, maxw=2600, words=[w(57.85, 'you', s=150), w(57.90, 'just', s=150), w(57.95, 'need', s=150), w(58.11, 'to', s=150), w(58.21, 'take', s=150), w(58.40, 'the', s=150), w(58.54, 'next', s=150), w(58.72, 'step.', 'ital', 190, LD)]),
    dict(t0=61.25, t1=63.70, anchor='xy', x=230, y=150, maxw=2400, words=[w(61.25, "you're", 'ital', 240)]),
    dict(t0=62.97, t1=DUR + 1, anchor='low', y=1450, maxw=2600, words=[w(62.97, 'and', 'ital', 210), w(63.23, "that's", 'ital', 210), w(63.70, 'where', 'ital', 210), w(64.10, 'your', 'ital', 210), w(64.43, 'life', 'ital', 210, LD), w(64.77, 'starts', 'ital', 210, LD)]),
]

GIANTS = [
    dict(t0=0.78, t1=1.64, full='MINUTE', times=[0.0], size=950, color=LD),
    dict(t0=1.64, t1=2.90, full='CHANGE', times=[1.64], size=950, color=B),
    dict(t0=2.90, t1=3.71, full='ANXIETY', times=[2.90], size=950, color=LD),
    dict(t0=17.20, t1=18.80, full='WAITING IS.', times=[17.20, 17.73], size=900, color=B, cy=700),
    dict(t0=32.57, t1=34.10, full='STOP WAITING', times=[32.57, 32.86], size=900, color=LD),
    dict(t0=48.00, t1=51.40, full='I SURVIVED THAT', times=[48.00, 48.13, 48.71], size=900, color=B, cy=700),
    dict(t0=61.85, t1=63.70, full='ALREADY BRAVE', times=[61.85, 62.54], size=900, color=LD, cy=780),
]

STACKS_TL = [
    dict(t0=12.75, t1=15.21, y=380, lines=[(12.75, [('but it', 'inter', 112, B), ('never', 'inter', 112, LD), ('leaves.', 'inter', 112, B)]),
                                           (14.07, [('so you', 'inter', 122, B), ('never', 'inter', 122, LD), ('start.', 'inter', 122, B)])]),
    dict(t0=36.10, t1=38.77, y=330, lines=[(36.57, [('shaking hands', 'inter', 135, B)]), (37.43, [('racing heart', 'inter', 150, B)]),
                                           (38.13, [('do it', 'inter', 175, B), ('anyway.', 'ital', 210, LD)])]),
    dict(t0=58.87, t1=61.25, y=380, lines=[(58.87, [('anxious.', 'inter', 140, B)]), (59.54, [('not ready.', 'inter', 155, B)]),
                                           (60.30, [('try', 'inter', 185, B), ('anyway.', 'ital', 220, LD)])]),
]

STAIRS = dict(t0=-5, t1=-4, x0=0, y0=1700, sw=175, dy=200, hdr=(0, '', 0, 0), steps=[(0, 'x')])

TWS = [
    dict(t0=17.93, t1=20.20, y=1560, lines=[(17.93, 1.3, 'because every time you run from it')]),
    dict(t0=23.37, t1=26.63, y=1420, lines=[(23.37, 1.3, 'every time you check your pulse')]),
    dict(t0=38.77, t1=41.17, y=1450, lines=[(38.77, 1.0, 'go out. put the phone down')]),
    dict(t0=41.17, t1=46.50, y=1440, lines=[(41.17, 0.8, 'every time you act anyway,'), (44.10, 1.5, 'even though your anxiety tells you not to')]),
]

PUNCH2 = [(12.75, 14.07, 1.10), (14.07, 15.21, 1.20), (23.37, 26.63, 1.10), (36.10, 37.43, 1.12), (37.43, 38.77, 1.22), (41.17, 44.10, 1.08)]

def blurpush(fr, t, t0, t1, z1, px, py, bstart):
    u = (t - t0) / (t1 - t0)
    z = 1 + (z1 - 1) * ease(u)
    out = zoom_about(fr, z, px, py)
    bl = ease((t - bstart) / 0.35) if t >= bstart else 0
    return blurry(out, bl)

CUTS2 = [
    (4.40, 12.75, cut_wait),
    (31.20, 32.57, cut_J([(31.20, ('so here is the ', 'inter', 170, CREAM)), (31.83, ('simple ', 'ital', 420, CREAM)), (32.32, ('FIX', 'anton', 420, LIL))])),
    CUTS[2],
    (51.40, 52.90, CUTS[3][2]),
    (55.79, 57.85, CUTS[4][2]),
]

def render2(fr, fi):
    global TOPO
    t = fi / FPS
    for (a, b, fn) in CUTS2:
        if a <= t < b:
            if TOPO is None: TOPO = make_topo()
            out = TOPO.copy(); fn(out, t); draw_timer2(out, t); return out
    orig = fr
    # blur push segments
    if 26.63 <= t < 29.10:
        out = blurpush(fr, t, 26.63, 29.10, 1.28, 1100, 760, 27.0)
        px = 1900
        pop_draw(out, t, 26.63, 'your brain learns', 'inter', 170, B, px, 520, 'blur', 0.8)
        pop_draw(out, t, 27.90, 'this is', 'inter', 170, B, px, 760, 'blur', 0.8)
        pop_draw(out, t, 28.47, 'dangerous', 'ital', 420, LD, px - 20, 930, 'blur', 0.95)
        draw_timer2(out, t); return out
    if 52.90 <= t < 55.79:
        out = blurpush(fr, t, 52.90, 55.79, 1.35, 3300, 900, 53.1)
        x = 300
        pop_draw(out, t, 52.90, 'watching', 'inter', 170, B, x, 420, 'blur', 0.8)
        pop_draw(out, t, 53.08, 'your life', 'inter', 170, B, x + wlen('watching ', 'inter', 170), 420, 'blur', 0.8)
        pop_draw(out, t, 53.61, 'through the', 'inter', 170, B, x, 640, 'blur', 0.8)
        pop_draw(out, t, 54.25, 'window', 'ital', 360, B, x + wlen('through the ', 'inter', 170), 560, 'blur', 0.9)
        pop_draw(out, t, 54.57, 'should', 'inter', 170, B, x, 1020, 'blur', 0.8)
        pop_draw(out, t, 55.02, 'TERRIFY', 'anton', 420, LD, x + wlen('should ', 'inter', 170), 930, 'smash')
        pop_draw(out, t, 55.53, 'you.', 'inter', 170, B, x + wlen('should ', 'inter', 170) + wlen('TERRIFY ', 'anton', 420), 1020, 'blur', 0.8)
        draw_timer2(out, t); return out
    out = fr
    for (a, b, z) in PUNCH2:
        if a <= t < b:
            cx, cy = face_center(t); out = zoom_about(fr, z, cx, cy); break
    # PROBLEM impact zoom
    if 3.71 <= t < 4.40:
        cx, cy = face_center(t); k = math.exp(-(t - 3.71) * 9)
        out = zoom_about(fr, 1.0 + 0.10 * (1 - k) + 0.04, cx, cy)
    if 22.54 <= t < 23.37:
        cx, cy = face_center(t); out = zoom_about(fr, 1.06 + 0.03 * ((t - 22.54) > 0.26) + 0.03 * ((t - 22.54) > 0.57), cx, cy)
    out = out.copy() if out is fr else out
    draw_giants(out, orig if out is not orig else orig.copy(), t, fi, GIANTS)
    draw_stairs(out, t, STAIRS)
    for s in STACKS_TL: draw_stack_tl(out, t, s)
    for b in WP: draw_wp(out, t, b)
    for it in TWS: draw_tw(out, t, it)
    draw_timer2(out, t)
    return out

if MODE == 'test':
    times = [float(x) for x in ARGV[4].split(',')]
    for tt in times:
        fi = int(round(tt * FPS))
        p = reader(fi, 1); buf = p.stdout.read(W * H * 3); p.wait()
        fr = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy()
        o = render2(fr, fi)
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
        enc.stdin.write(np.ascontiguousarray(render2(fr, fi)).tobytes())
        fi += 1
        if fi % 60 == 0: print('frame', fi, flush=True)
    enc.stdin.close(); enc.wait(); print('done', fi)
