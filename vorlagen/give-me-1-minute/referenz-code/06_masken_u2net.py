import subprocess, sys, numpy as np
from rembg import new_session, remove
from PIL import Image
V=sys.argv[1]; out=sys.argv[2]
segs=[(0.0,3.25),(11.6,12.7),(29.7,30.85),(47.9,51.45),(61.5,63.05)]
FPS=30
s=new_session('u2net_human_seg')
W,H=1920,1080
for a,b in segs:
    f0=int(round(a*FPS)); n=int(round((b-a)*FPS))+1
    p=subprocess.Popen(['ffmpeg','-v','error','-ss',f'{f0/FPS:.4f}','-i',V,'-frames:v',str(n),'-vf',f'scale={W}:{H}','-f','rawvideo','-pix_fmt','rgb24','-'],stdout=subprocess.PIPE)
    for i in range(n):
        buf=p.stdout.read(W*H*3)
        if len(buf)<W*H*3: break
        im=Image.frombytes('RGB',(W,H),buf)
        m=remove(im,session=s,only_mask=True)
        m.save(f'{out}/m_{f0+i:05d}.png')
    p.wait(); print('done',a,b,flush=True)
