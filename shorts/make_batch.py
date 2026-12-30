#!/usr/bin/env python3
"""XSX short-form hybrid template: Blender/code animated segments -> 5-8s punchy shorts.
Add a variant = add one dict to BATCH. No re-render of 3D needed for hook/text/grade variants.
"""
import subprocess, os, json
ROOT=os.path.expanduser("~/workspace/your_files/xsx-studio-part1/xsx_studio")
OUT=os.path.join(ROOT,"shorts/output"); os.makedirs(OUT,exist_ok=True)
FONT="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
BATCH=[
 dict(id="01-noir-past",src="blender/output/xsx-blender-noir-shot.mp4",start=0,dur=6,loop=True,hook="DO NOT TRUST|YOUR PAST",sub="XSX STUDIO"),
 dict(id="02-envelope",src="output/final/xsx-props-sound-demo-v16.mp4",start=6.5,dur=6,hook="DO NOT|OPEN IT",sub="XSX STUDIO"),
 dict(id="03-return",src="output/final/xsx-props-sound-demo-v16.mp4",start=0,dur=6,hook="HE CAME|BACK",sub="XSX STUDIO"),
 dict(id="04-last-tick",src="output/final/production/xsx-story-b-last-tick.mp4",start=26,dur=7,hook="IT TICKED|AGAIN",sub="THE LAST TICK"),
 dict(id="05-kite",src="output/final/production/xsx-story-c-wind-above-city.mp4",start=19,dur=7,hook="CATCH|THE WIND",sub="WIND ABOVE THE CITY"),
 dict(id="06-wide",src="output/final/production/xsx-story-c-wind-above-city.mp4",start=29,dur=7,hook="ONE SKY|ONE CHANCE",sub="XSX STUDIO"),
]
def esc(s): return s.replace("'","\\'").replace(":","\\:")
for v in BATCH:
    src=os.path.join(ROOT,v["src"]); out=os.path.join(OUT,f"xsx-short-{v['id']}.mp4")
    hook=esc(v["hook"]); sub=esc(v["sub"]); d=v["dur"]
    lines=hook.split("|")
    vf=(f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        f"eq=contrast=1.08:saturation=1.12,vignette=PI/4.5,"
        f"drawbox=x=0:y=120:w=1080:h=300:color=black@0.38:t=fill,"
        + "".join(f"drawtext=fontfile={FONT}:text='{esc(l)}':fontsize=84:fontcolor=white:borderw=3:bordercolor=black@0.6:x=(w-text_w)/2:y={150+i*105}," for i,l in enumerate(lines)) +
        f"drawtext=fontfile={FONT}:text='{sub}':fontsize=42:fontcolor=white@0.92:borderw=2:bordercolor=black@0.6:x=(w-text_w)/2:y=h-220,"
        f"fade=t=in:st=0:d=0.25,fade=t=out:st={d-0.35}:d=0.35")
    cmd=["ffmpeg","-y","-v","error"]
    if v.get("loop"): cmd+=["-stream_loop","-1"]
    cmd+=["-ss",str(v["start"]),"-t",str(d),"-i",src,"-vf",vf,
          "-af","loudnorm=I=-14:TP=-1.5:LRA=11,afade=t=out:st="+str(d-0.35)+":d=0.35",
          "-r","30","-c:v","libx264","-pix_fmt","yuv420p","-crf","19","-preset","veryfast",
          "-c:a","aac","-ar","48000","-ac","2","-movflags","+faststart",out]
    # blender clip has no audio: add silent track fallback
    r=subprocess.run(cmd,capture_output=True,text=True)
    if r.returncode!=0:
        cmd2=["ffmpeg","-y","-v","error","-stream_loop","-1","-ss",str(v["start"]),"-t",str(d),"-i",src,
              "-f","lavfi","-t",str(d),"-i","anullsrc=r=48000:cl=stereo","-vf",vf,"-map","0:v","-map","1:a",
              "-r","30","-c:v","libx264","-pix_fmt","yuv420p","-crf","19","-preset","veryfast",
              "-c:a","aac","-ar","48000","-ac","2","-shortest","-movflags","+faststart",out]
        r=subprocess.run(cmd2,capture_output=True,text=True)
        if r.returncode!=0: raise SystemExit(v["id"]+" "+r.stderr[-800:])
    print(out, os.path.getsize(out))
# phone QC sheet 390px wide thumbs + posters
thumbs=[]
for v in BATCH:
    p=os.path.join(OUT,f"xsx-short-{v['id']}-poster.png")
    subprocess.run(["ffmpeg","-y","-v","error","-ss","1.5","-i",os.path.join(OUT,f"xsx-short-{v['id']}.mp4"),"-frames:v","1",p],check=True)
    thumbs.append(p)
from PIL import Image
ims=[Image.open(p).resize((390,693)) for p in thumbs]
sheet=Image.new("RGB",(390*3,693*2),"black")
for i,im in enumerate(ims): sheet.paste(im,((i%3)*390,(i//3)*693))
sheet.save(os.path.join(OUT,"xsx-shorts-batch1-phone390.png"))
print("sheet done")
