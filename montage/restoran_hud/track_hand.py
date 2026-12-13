import sys,json,subprocess,numpy as np
import mediapipe as mp
from mediapipe.tasks import python as mpp
from mediapipe.tasks.python import vision
src,out=sys.argv[1],sys.argv[2]
W,H=540,960
p=subprocess.Popen(['ffmpeg','-v','error','-i',src,'-vf',f'scale={W}:{H},fps=30','-f','rawvideo','-pix_fmt','rgb24','-'],stdout=subprocess.PIPE)
opts=vision.HandLandmarkerOptions(base_options=mpp.BaseOptions(model_asset_path='hand_landmarker.task'),running_mode=vision.RunningMode.VIDEO,num_hands=1,min_hand_detection_confidence=0.2,min_hand_presence_confidence=0.2,min_tracking_confidence=0.2)
det=vision.HandLandmarker.create_from_options(opts)
res=[];i=0
while True:
    b=p.stdout.read(W*H*3)
    if len(b)<W*H*3:break
    img=np.frombuffer(b,np.uint8).reshape(H,W,3)
    r=det.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB,data=img),int(i*1000/30))
    if r.hand_landmarks:
        lm=r.hand_landmarks[0];res.append([[round(l.x,4),round(l.y,4)] for l in lm])
    else: res.append(None)
    i+=1
json.dump(res,open(out,'w'));print(src.split('/')[-1],i,'frames,',sum(1 for r in res if r),'with hand')
