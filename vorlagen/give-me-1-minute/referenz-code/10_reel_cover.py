import math, numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
W,H=1080,1920
ph=Image.open('/mnt/user-data/uploads/1ebb3dab-image.jpg').convert('RGB')
s=H/ph.size[1]; ph=ph.resize((int(ph.size[0]*s),H),Image.LANCZOS)
cx=int(0.43*ph.size[0]); x0=max(0,min(ph.size[0]-W,cx-W//2))
im=ph.crop((x0,0,x0+W,H)).convert('RGBA')
g=Image.new('RGBA',(W,H),(0,0,0,0)); d=ImageDraw.Draw(g)
for y in range(1100): d.line((0,y,W,y),fill=(20,15,25,int(140*(1-y/1100)**0.8)))
im=Image.alpha_composite(im,g)
f=ImageFont.truetype('InterTight900.ttf',158)
lines=["i'm gonna","change your","perception","about anxiety"]
def tw(t,tr=-6): return sum(f.getlength(c) for c in t)+tr*(len(t)-1)
size=158
while max(tw(l) for l in lines)>900: size-=4; f=ImageFont.truetype('InterTight900.ttf',size)
step=int(size*0.86); y0=330
sh=Image.new('RGBA',(W,H),(0,0,0,0)); tx=Image.new('RGBA',(W,H),(0,0,0,0))
ds=ImageDraw.Draw(sh); dt=ImageDraw.Draw(tx)
boxes=[]
for i,l in enumerate(lines):
    w=tw(l); x=(W-w)/2; y=y0+i*step
    xx=x
    for c in l:
        ds.text((xx+2,y+4),c,font=f,fill=(0,0,0,110)); dt.text((xx,y),c,font=f,fill=(255,255,255,255)); xx+=f.getlength(c)-6
    boxes.append((x,y,x+w))
im=Image.alpha_composite(im,sh.filter(ImageFilter.GaussianBlur(4))); im=Image.alpha_composite(im,tx)
d=ImageDraw.Draw(im)
def sparkle(cx,cy,r,wd):
    pts=[]
    for k in range(8):
        a=k*math.pi/4; rr=r if k%2==0 else r*0.32
        pts.append((cx+rr*math.sin(a),cy-rr*math.cos(a)))
    d.line(pts+[pts[0]],fill=(255,255,255,255),width=wd,joint='curve')
top=boxes[0]
sparkle(top[2]+40,top[1]+10,34,5); sparkle(top[0]-35,top[1]+30,22,4)
last=boxes[-1]; yb=last[1]+size*1.08
pts=[(x, yb+9*math.sin((x-last[0])/22*2*math.pi)) for x in range(int(last[0]+60),int(last[2]-60),2)]
d.line(pts,fill=(255,255,255,255),width=6,joint='curve')
ex,ey=pts[-1]; sx,sy=ex+45,ey
st=[]
for k in range(10):
    a=k*math.pi/5; rr=24 if k%2==0 else 10
    st.append((sx+rr*math.sin(a),sy-rr*math.cos(a)))
d.polygon(st,fill=(244,166,215,255))
import os; os.makedirs('/mnt/user-data/outputs/reel-covers',exist_ok=True)
im.convert('RGB').save('/mnt/user-data/outputs/reel-covers/cover_1minanxiety_eibsee.png')
im.convert('RGB').resize((540,960)).save('full.jpg'); im.convert('RGB').crop((0,240,1080,1680)).resize((540,720)).save('crop.jpg')
print(size, boxes)
