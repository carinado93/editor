import cv2, numpy as np, subprocess, json, sys
V=sys.argv[1]
c=cv2.CascadeClassifier('/home/claude/anx/haarcascade_frontalface_default.xml')
W,H=960,540
p=subprocess.Popen(['ffmpeg','-v','error','-i',V,'-vf',f'fps=6,scale={W}:{H}','-f','rawvideo','-pix_fmt','gray','-'],stdout=subprocess.PIPE)
out=[];i=0
while True:
    b=p.stdout.read(W*H)
    if len(b)<W*H: break
    g=np.frombuffer(b,np.uint8).reshape(H,W)
    f=c.detectMultiScale(g,1.1,5,minSize=(80,80))
    if len(f):
        x,y,w,h=max(f,key=lambda r:r[2]*r[3]); out.append([i/6,int(x*4),int(y*4),int(w*4),int(h*4)])
    i+=1
json.dump(out,open('/home/claude/anx/faces.json','w')); print(len(out),i)
