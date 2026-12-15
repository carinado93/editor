import subprocess, sys, os, numpy as np, cv2
from rembg import new_session, remove
from PIL import Image
V=sys.argv[1]; out=sys.argv[2]; old='/home/claude/v2/masks/'
segs=[(0.95,4.65),(10.85,14.5),(55.1,57.25)]
FPS=30; s=new_session('isnet-general-use'); W,H=1920,1080
k=np.ones((61,61),np.uint8)
for a,b in segs:
    f0=int(round(a*FPS)); n=int(round((b-a)*FPS))+1
    p=subprocess.Popen(['ffmpeg','-v','error','-ss',f'{f0/FPS:.4f}','-i',V,'-frames:v',str(n),'-vf',f'scale={W}:{H}','-f','rawvideo','-pix_fmt','rgb24','-'],stdout=subprocess.PIPE)
    for i in range(n):
        buf=p.stdout.read(W*H*3)
        if len(buf)<W*H*3: break
        im=Image.frombytes('RGB',(W,H),buf)
        m=np.asarray(remove(im,session=s,only_mask=True))
        fi=f0+i; op=old+'m_%05d.png'%fi
        if os.path.exists(op):
            u=cv2.imread(op,0); u=cv2.dilate((u>100).astype(np.uint8)*255,k)
            u=cv2.GaussianBlur(u,(0,0),12)
            m=np.minimum(m,u)
        cv2.imwrite(out+'/m_%05d.png'%fi,m)
    p.wait(); print('done',a,b,flush=True)
