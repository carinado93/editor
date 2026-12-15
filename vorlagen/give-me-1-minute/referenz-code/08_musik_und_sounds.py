import numpy as np, json, scipy.io.wavfile as wf
from scipy.signal import butter, lfilter
SR=44100
sr, voice = wf.read('voice.wav'); voice = voice.astype(np.float32)/32768
N = len(voice); T = N/SR
rng = np.random.default_rng(1)
def lp(x, fc, o=2): b,a=butter(o, fc/(SR/2)); return lfilter(b,a,x)
def hp(x, fc, o=2): b,a=butter(o, fc/(SR/2), 'high'); return lfilter(b,a,x)
def bp(x, lo, hi): b,a=butter(2,[lo/(SR/2),hi/(SR/2)],'band'); return lfilter(b,a,x)
def env(n, a, d, sus=0.0):
    t=np.arange(n)/SR; e=np.minimum(1,t/max(a,1e-4))*np.exp(-np.maximum(0,t-a)/max(d,1e-4)); return e
def saw(f, n, det=0.0):
    t=np.arange(n)/SR; return 2*((t*f*(1+det))%1)-1
mtof=lambda m: 440*2**((m-69)/12)

# ---------------- MUSIC ----------------
bpm=100; beat=60/bpm; bar=4*beat
music=np.zeros((N,2),np.float32)
chords=[[57,60,64],[53,57,60],[48,52,55],[55,59,62]]  # Am F C G
bass=[45,41,36,43]
def add(sig, t0, gain=1.0, pan=0.0):
    i=int(t0*SR); j=min(N,i+len(sig))
    if j<=i: return
    s=sig[:j-i]*gain
    music[i:j,0]+=s*(1-pan)*0.5*2**0.5; music[i:j,1]+=s*(1+pan)*0.5*2**0.5
# intensity curve
def inten(t):
    if t<4: return 0.45
    if t<20: return 0.55+0.15*(t-4)/16
    if t<39: return 0.7+0.1*(t-20)/19
    if t<54.6: return 0.8+0.15*(t-39)/15.6
    return 1.0
nb=int(T/bar)+2
for k in range(nb):
    t0=k*bar; ci=k%4; I=inten(t0)
    n=int(bar*SR)
    # pad
    pad=np.zeros(n)
    for m in chords[ci]:
        for det in (-0.004,0.0,0.005): pad+=saw(mtof(m+12 if m<52 else m),n,det)
    pad=lp(pad,900+900*I); e=np.minimum(1,np.arange(n)/SR/0.8)*np.minimum(1,(n-np.arange(n))/SR/0.3)
    add(pad*e*0.05,t0)
    # pulsing bass eighths
    for s in range(8):
        tt=t0+s*beat/2; nn=int(beat/2*SR)
        b=saw(mtof(bass[ci]),nn)+0.5*saw(mtof(bass[ci])*0.5,nn)
        b=lp(b,180+250*I)*env(nn,0.005,0.12)
        add(b*0.32*(0.8 if s%2 else 1.0)*I,tt)
    # arpeggio (motivational) from 8s
    if t0>=7:
        notes=[chords[ci][0]+12,chords[ci][1]+12,chords[ci][2]+12,chords[ci][1]+12]*2
        for s,m in enumerate(notes):
            tt=t0+s*beat/2; nn=int(0.6*SR); t=np.arange(nn)/SR; f=mtof(m)
            p=(np.sin(2*np.pi*f*t)+0.35*np.sin(2*np.pi*2*f*t)+0.12*np.sin(2*np.pi*3*f*t))*np.exp(-t/0.28)
            add(p*0.08*I,tt,pan=0.3 if s%2 else -0.3)
    # kick from 20s on beats 1 & 3, all beats after 39s
    if t0>=19:
        for s in range(4):
            if t0<38 and s%2: continue
            tt=t0+s*beat; nn=int(0.35*SR); t=np.arange(nn)/SR
            f=50+80*np.exp(-t/0.03); ph=2*np.pi*np.cumsum(f)/SR
            add(np.sin(ph)*np.exp(-t/0.12)*0.35*I,tt)
# riser into the ending + final hit
rs, re_ = 53.6, 55.16
nn=int((re_-rs)*SR); t=np.arange(nn)/SR
riser=hp(rng.normal(size=nn),400)*(t/(re_-rs))**2*0.12
sw=np.sin(2*np.pi*np.cumsum(200+900*(t/(re_-rs))**2)/SR)*(t/(re_-rs))**2*0.05
add(riser+sw,rs)
# fade music start/end
fade=np.ones(N); fi=int(0.6*SR); fade[:fi]=np.linspace(0,1,fi)
fo=int(1.2*SR); fade[-fo:]=np.linspace(1,0,fo)
music*=fade[:,None]
music/=np.max(np.abs(music))+1e-9

# ---------------- SFX ----------------
sfx=np.zeros((N,2),np.float32)
def put(sig,t0,g=1.0,pan=0.0):
    i=int(max(0,t0)*SR); j=min(N,i+len(sig))
    if j<=i: return
    s=sig[:j-i]*g; sfx[i:j,0]+=s*(1-pan*0.5); sfx[i:j,1]+=s*(1+pan*0.5)
def type_click():
    n=int(0.05*SR); t=np.arange(n)/SR
    c=bp(rng.normal(size=n),1800,6000)*np.exp(-t/0.008)
    c+=0.4*np.sin(2*np.pi*rng.uniform(900,1300)*t)*np.exp(-t/0.006)
    return c*0.9
def swell_in(dur=0.45):   # fade-in whoosh, peaks at the end (word appears)
    n=int(dur*SR); t=np.arange(n)/SR
    nz=rng.normal(size=n); e=(t/dur)**2.2
    h=hp(nz,300); s=(lp(h,2500)*(1-t/dur)+lp(h,5500)*(t/dur))*e
    s+=0.25*np.sin(2*np.pi*np.cumsum(300+500*t/dur)/SR)*e
    return s*0.5
def fade_out(dur=0.5):
    n=int(dur*SR); t=np.arange(n)/SR; e=(1-t/dur)**2
    return lp(hp(rng.normal(size=n),400),3000)*e*0.25
def whoosh(dur=0.35):
    n=int(dur*SR); t=np.arange(n)/SR; x=t/dur
    e=np.sin(np.pi*x)**2
    s=bp(rng.normal(size=n),300,4000)*e
    return s*0.6
def boom():
    n=int(1.6*SR); t=np.arange(n)/SR
    f=45+70*np.exp(-t/0.05); s=np.sin(2*np.pi*np.cumsum(f)/SR)*np.exp(-t/0.45)
    s+=0.35*lp(rng.normal(size=n),900)*np.exp(-t/0.25)
    s+=0.15*np.sin(2*np.pi*110*t)*np.exp(-t/0.6)
    return s*0.9
def bang():
    n=int(0.9*SR); t=np.arange(n)/SR
    f=60+120*np.exp(-t/0.03); s=np.sin(2*np.pi*np.cumsum(f)/SR)*np.exp(-t/0.22)
    s+=0.5*bp(rng.normal(size=n),800,5000)*np.exp(-t/0.05)
    return s*0.8
def stamp():
    n=int(0.6*SR); t=np.arange(n)/SR
    s=np.sin(2*np.pi*np.cumsum(70+90*np.exp(-t/0.02))/SR)*np.exp(-t/0.12)
    s+=0.8*lp(rng.normal(size=n),2500)*np.exp(-t/0.03)
    return s*0.9
def paper():
    n=int(0.4*SR); t=np.arange(n)/SR; x=t/0.4
    return bp(rng.normal(size=n),1500,7000)*np.sin(np.pi*x)**1.5*(0.6+0.4*np.sin(2*np.pi*35*t))*0.35
def page():
    n=int(0.55*SR); t=np.arange(n)/SR; x=t/0.55
    return bp(rng.normal(size=n),800,6000)*np.sin(np.pi*x)**2*(0.7+0.3*np.sin(2*np.pi*18*t))*0.5
def check():
    n=int(0.25*SR); t=np.arange(n)/SR
    return (np.sin(2*np.pi*1320*t)+0.5*np.sin(2*np.pi*1980*t))*np.exp(-t/0.06)*0.25
def scribble():
    n=int(0.45*SR); t=np.arange(n)/SR
    return bp(rng.normal(size=n),1200,5000)*(0.5+0.5*np.sign(np.sin(2*np.pi*14*t)))*0.3
def fill():
    n=int(1.8*SR); t=np.arange(n)/SR
    return np.sin(2*np.pi*np.cumsum(300+500*t/1.8)/SR)*np.minimum(1,t/0.2)*np.exp(-np.maximum(0,t-1.6)/0.1)*0.12
def fall():
    n=int(0.8*SR); t=np.arange(n)/SR
    s=np.sin(2*np.pi*np.cumsum(900-700*t/0.8)/SR)*np.exp(-t/0.5)*0.15
    return s+whoosh(0.8)*0.7

ev=json.load(open('events2.json'))
last_tick=-1
for t0,kind in ev:
    if kind=='tick':
        # typewriter burst: 3-5 clicks across the word
        k=rng.integers(3,6)
        for i in range(k): put(type_click(), t0+i*0.045, 0.5, rng.uniform(-0.3,0.3))
    elif kind=='pop':
        s=swell_in(); put(s, t0-len(s)/SR+0.04, 0.55)
        pass
    elif kind=='bang': put(bang(),t0,0.8)
    elif kind=='boom':
        s=swell_in(0.6); put(s,t0-0.58,0.7); put(boom(),t0,0.65)
    elif kind=='stamp': put(stamp(),t0,0.9)
    elif kind=='whoosh': put(whoosh(),t0,0.8)
    elif kind=='swish': put(whoosh(0.22),t0-0.05,0.45)
    elif kind=='paper': put(paper(),t0,0.9,0.4)
    elif kind=='page': put(page(),t0,1.0)
    elif kind=='check': put(check(),t0,0.9)
    elif kind=='scribble': put(scribble(),t0,0.9)
    elif kind=='fill': put(fill(),t0,1.0)
    elif kind=='fall': put(fall(),t0,0.9)
# fade-outs at cutaway ends (text leaving)
for t0 in []:
    put(fade_out(),t0-0.1,0.7)
sfx/=max(1.0,np.max(np.abs(sfx)))

# ---------------- MIX ----------------
vp=np.max(np.abs(voice))
mix = voice*1.0 + music*0.13*vp/0.9 + sfx*0.42*vp
# gentle ducking of music where voice is loud
mix = np.tanh(mix*1.05)/np.tanh(1.05)
wf.write('mix.wav',SR,(np.clip(mix,-1,1)*32767).astype(np.int16))
wf.write('music_only.wav',SR,(music*0.8*32767).astype(np.int16))
print('ok',T)
