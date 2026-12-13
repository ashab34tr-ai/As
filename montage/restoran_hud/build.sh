#!/bin/bash
# usage: build.sh <clip_snap.mov> <clip_gestures.mov>  (run from this folder; needs frames/ from render_anim.js)
A=$1; B=$2
ffmpeg -v error -y -ss 0.6 -t 1.85 -i "$A" -ss 3.0 -i "$B" -framerate 30 -i frames/%04d.png -filter_complex "
[0:v]scale=1080:1920:flags=lanczos,fps=30,setsar=1[a];[1:v]scale=1080:1920:flags=lanczos,fps=30,setsar=1[b];[a][b]concat=n=2:v=1:a=0[v];
[v]eq=brightness=-0.03:contrast=1.06:saturation=0.92,colorbalance=bs=0.06:bm=0.03:rh=0.02,vignette=PI/6,trim=duration=14.45,setpts=PTS-STARTPTS[g];
[g][2:v]overlay=shortest=1,format=yuv420p[vo];
[0:a]aresample=48000,aformat=channel_layouts=stereo[aa];[1:a]aresample=48000,aformat=channel_layouts=stereo[ab];[aa][ab]concat=n=2:v=0:a=1,atrim=duration=14.45,loudnorm=I=-14:TP=-1.5:LRA=11[ao]" \
 -map "[vo]" -map "[ao]" -c:v libx264 -crf 20 -preset slow -maxrate 14M -bufsize 28M -c:a aac -b:a 192k -movflags +faststart restoran_story_draft1.mp4
