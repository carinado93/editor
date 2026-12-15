import sys
sys.argv=['x','/dev/null','none','/tmp']
src=open('/home/claude/anx/scripts/render.py').read()
exec(src[:src.index("if MODE == 'test':")])
from rembg import new_session, remove
ph=Image.open('/mnt/user-data/uploads/0b3532c9-image.jpg').convert('RGB')
pw,phh=ph.size; ch=int(pw*9/16); y0=40
crop=ph.crop((0,y0,pw,y0+ch)).resize((W,H),Image.LANCZOS)
OX=980
strip=ph.crop((0,0,int(pw*0.12),phh)).resize((OX+400,H),Image.BICUBIC).filter(ImageFilter.GaussianBlur(30))
canvas=Image.new('RGB',(W,H)); canvas.paste(strip,(0,0))
fm=Image.new('L',crop.size,255); d=ImageDraw.Draw(fm)
for i in range(300): d.line((i,0,i,H),fill=int(255*i/300))
canvas.paste(crop,(OX,0),fm)
base=np.array(canvas)
s=new_session('isnet-general-use')
m=remove(canvas.resize((1920,1080)),session=s,only_mask=True)
u=remove(canvas.resize((1920,1080)),session=new_session('u2net_human_seg'),only_mask=True)
M=np.minimum(np.asarray(m),cv2.GaussianBlur(cv2.dilate((np.asarray(u)>100).astype(np.uint8)*255,np.ones((41,41),np.uint8)),(0,0),10))
M=cv2.resize(M,(W,H)).astype(np.float32)/255; M=np.clip((M-0.35)/0.35,0,1)[...,None]
comp=base.copy()
X=130; avail=1780-X
for i,(txt,y) in enumerate([('STARTING',1130),('OVER',1600)]):
    f=font('anton',700); sz=int(700*min(1,avail/f.getlength('STARTING')))
    g=rich((((txt,'anton',sz,LILD),),),lh=1.0)
    blend(comp,g,X-80,y-g.size[1]/2)
out=(comp.astype(np.float32)*(1-M)+base.astype(np.float32)*M).astype(np.uint8)
blend(out,rich(((('give me 1 minute…','ital',230,BROWN),),),glow=GLOW),X-80,120)
blend(out,rich(((("I'LL CHANGE HOW YOU",'anton',210,BROWN),),(("FEEL ABOUT",'anton',210,BROWN),)),glow=GLOW,lh=1.0),X-80,400)
o=Image.fromarray(out)
o.resize((1920,1080),Image.LANCZOS).save('/home/claude/v2/startingover_thumbnail.jpg',quality=90)
o.resize((1280,720),Image.LANCZOS).save('/home/claude/v2/thumb_p.png')
