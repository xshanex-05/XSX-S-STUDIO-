#!/usr/bin/env python3
"""XSX Studio detective v3 — silhouette-first, back-view hero like keyframe.
Hand-authored Bezier paths, layered: silhouette / shadow / mid / rim / ink.
"""
import math, random
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W,H=1080,1920
random.seed(7)

def bez(p0,p1,p2,p3,n=40):
    pts=[]
    for i in range(n+1):
        t=i/n; u=1-t
        pts.append((u**3*p0[0]+3*u*u*t*p1[0]+3*u*t*t*p2[0]+t**3*p3[0],
                    u**3*p0[1]+3*u*u*t*p1[1]+3*u*t*t*p2[1]+t**3*p3[1]))
    return pts
def path(segs):
    pts=[]
    for s in segs: pts+=bez(*s)[:-1]
    return pts
def poly(d,pts,fill): d.polygon(pts,fill=fill)
def grad_poly(img,pts,c1,c2,vertical=True):
    xs=[p[0] for p in pts]; ys=[p[1] for p in pts]
    x0,x1,y0,y1=int(min(xs)),int(max(xs))+1,int(min(ys)),int(max(ys))+1
    if x1<=x0 or y1<=y0: return
    g=Image.new('RGB',(x1-x0,y1-y0))
    gd=ImageDraw.Draw(g)
    span=(y1-y0) if vertical else (x1-x0)
    for i in range(span):
        t=i/max(span-1,1)
        c=tuple(int(c1[k]+(c2[k]-c1[k])*t) for k in range(3))
        if vertical: gd.line([(0,i),(x1-x0,i)],fill=c)
        else: gd.line([(i,0),(i,y1-y0)],fill=c)
    m=Image.new('L',(x1-x0,y1-y0),0)
    ImageDraw.Draw(m).polygon([(x-x0,y-y0) for x,y in pts],fill=255)
    img.paste(g,(x0,y0),m)
def glow_text(img,xy,text,color,size,vertical=True):
    try: f=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',size)
    except: f=ImageFont.load_default()
    layer=Image.new('RGBA',(W,H),(0,0,0,0)); d=ImageDraw.Draw(layer)
    x,y=xy
    for ch in text:
        d.text((x,y),ch,font=f,fill=color+(255,),anchor='mm')
        if vertical: y+=size*1.18
        else: x+=size*0.72
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(18)))
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(6)))
    img.alpha_composite(layer)

def city(img,t=0.0):
    d=ImageDraw.Draw(img,'RGBA')
    # sky gradient
    grad_poly(img,[(0,0),(W,0),(W,H),(0,H)],(6,12,24),(16,26,40))
    d=ImageDraw.Draw(img,'RGBA')
    # moon + halo
    for r,a in [(190,26),(150,40)]:
        d.ellipse([735-r,150-r,735+r,150+r],fill=(190,205,225,a))
    d.ellipse([645,60,825,240],fill=(205,216,230,235))
    d.ellipse([690,95,760,165],fill=(175,190,208,120))
    d.ellipse([745,160,800,215],fill=(180,195,212,110))
    # clouds
    for cx,cy,s in [(300,120,1),(650,90,1.3),(900,220,0.9),(150,300,0.8)]:
        for dx,dy,r in [(-120,10,90),(0,-20,120),(130,15,95)]:
            d.ellipse([cx+dx*s-r*s,cy+dy*s-r*0.45*s,cx+dx*s+r*s,cy+dy*s+r*0.45*s],fill=(10,17,30,215))
    # far skyline
    rng=random.Random(3)
    for layer,(base,col,hmin,hmax) in enumerate([(1080,(18,32,52),420,780),(1120,(12,24,42),520,900)]):
        x=-40
        while x<W+40:
            bw=rng.randint(70,150); bh=rng.randint(hmin,hmax)
            top=base-bh
            d.rectangle([x,top,x+bw,base],fill=col+(255,))
            if rng.random()<0.5: # spire
                d.polygon([(x+bw*0.3,top),(x+bw*0.5,top-rng.randint(60,170)),(x+bw*0.7,top)],fill=col+(255,))
            for _ in range(int(bw*bh/9000)):
                wx=rng.randint(x+8,x+bw-14); wy=rng.randint(top+16,base-30)
                warm=rng.random()<0.75
                d.rectangle([wx,wy,wx+6,wy+9],fill=(255,196,110,190) if warm else (150,210,235,170))
            x+=bw+rng.randint(4,26)
    # searchlight beams
    for bx,tx in [(640,470),(665,760)]:
        d.polygon([(bx,760),(tx-26,180),(tx+26,180)],fill=(200,220,245,9))
    # side buildings (perspective slabs)
    grad_poly(img,[(0,0),(215,120),(215,1420),(0,1560)],(10,18,32),(5,9,18),vertical=False)
    grad_poly(img,[(W,60),(905,190),(905,1400),(W,1500)],(9,16,30),(5,8,16),vertical=False)
    d=ImageDraw.Draw(img,'RGBA')
    rng=random.Random(11)
    for side in range(2):
        for _ in range(46):
            if side==0: wx=rng.randint(18,180); wy=rng.randint(160,1300)
            else: wx=rng.randint(930,1045); wy=rng.randint(240,1280)
            d.rectangle([wx,wy,wx+11,wy+17],fill=(255,190,105,rng.randint(70,210)))
    # elevated train bridge
    d.polygon([(215,1010),(905,880),(905,965),(215,1105)],fill=(8,13,24,255))
    d.line([(215,1010),(905,880)],fill=(70,95,125,255),width=5)
    # train
    tx=300+((t*260)%760)
    for i in range(5):
        cx=tx-i*118; cy=985-(cx-215)*0.188
        d.rounded_rectangle([cx,cy-58,cx+108,cy],radius=16,fill=(16,24,40,255),outline=(90,115,150,255),width=2)
        for k in range(4):
            d.rounded_rectangle([cx+10+k*25,cy-46,cx+30+k*25,cy-20],radius=4,fill=(255,205,125,235))
    for px in (330,700):
        py=1105-(px-215)*0.2
        d.rectangle([px,py,px+26,1420],fill=(7,11,20,255))
    # neon signs
    d.rounded_rectangle([96,300,196,760],radius=26,fill=(20,6,16,235),outline=(255,45,110,255),width=4)
    glow_text(img,(146,372),'HOTEL',(255,70,140),62)
    d.rounded_rectangle([918,430,1008,720],radius=22,fill=(4,16,24,235),outline=(40,200,235,255),width=4)
    glow_text(img,(963,492),'BAR',(90,220,250),56)
    d.rounded_rectangle([930,900,1022,1210],radius=22,fill=(24,16,4,235),outline=(255,180,60,255),width=4)
    glow_text(img,(976,958),'JAZZ',(255,195,80),50)
    d.rounded_rectangle([228,930,300,1220],radius=20,fill=(16,6,30,235),outline=(165,90,255,255),width=3)
    glow_text(img,(264,982),'NOIR',(190,130,255),40)
    # streetlamp
    d.line([(252,1420),(252,960)],fill=(5,8,14,255),width=13)
    for r,a in [(64,26),(40,44)]:
        d.ellipse([252-r,915-r,252+r,915+r],fill=(255,190,100,a))
    d.rounded_rectangle([236,892,268,940],radius=10,fill=(255,214,140,235),outline=(20,14,6,255),width=4)
    # wet street
    grad_poly(img,[(0,1400),(W,1360),(W,H),(0,H)],(13,22,36),(4,7,13))
    d=ImageDraw.Draw(img,'RGBA')
    # reflection streaks
    rng=random.Random(21)
    streaks=[(146,(255,60,130)),(252,(255,190,100)),(540,(120,190,235)),(963,(60,205,240)),(976,(255,185,70)),(264,(170,100,255))]
    for sx,col in streaks:
        for i in range(46):
            y=1420+i*11+rng.uniform(-3,3); wdt=rng.uniform(14,86)*(1-i/70)
            d.line([(sx-wdt/2+rng.uniform(-16,16),y),(sx+wdt/2+rng.uniform(-16,16),y)],fill=col+(rng.randint(36,130),),width=rng.randint(2,5))
    for _ in range(90): # puddle ripples
        x=rng.uniform(20,W-20); y=rng.uniform(1430,H-30); r=rng.uniform(8,42)
        d.ellipse([x-r,y-r*0.24,x+r,y+r*0.24],outline=(170,205,235,rng.randint(24,80)),width=2)

def rain(img,t=0.0,n=240,seed=5):
    d=ImageDraw.Draw(img,'RGBA'); rng=random.Random(seed)
    for i in range(n):
        x=(rng.uniform(-60,W)+t*140)%(W+120)-60
        y=(rng.uniform(0,H)+t*900)%H
        ln=rng.uniform(18,52)
        d.line([(x,y),(x-6,y+ln)],fill=(185,215,240,rng.randint(28,105)),width=2)

# ---------- detective: back 3/4 walking, silhouette-first ----------
def detective(img,cx=545,ground=1790,scale=1.0,phase=0.0,scarf_wave=0.0):
    """phase 0..1 walk cycle. Returns hand positions."""
    s=scale
    bob=math.sin(phase*math.pi*4)*7*s
    sway=math.sin(phase*math.pi*2)*10*s
    hip_y=ground-500*s+bob; sh_y=ground-960*s+bob
    cx+=sway*0.4
    d=ImageDraw.Draw(img,'RGBA')
    # contact shadow + reflection
    d.ellipse([cx-240*s,ground-26*s,cx+240*s,ground+34*s],fill=(0,0,0,150))
    # legs (stride): near leg forward, far leg back, alternating
    stride=math.sin(phase*math.pi*2)
    legs=[]
    for side,ph,dark in [(1,stride,False),(-1,-stride,True)]:
        fx=cx+side*52*s+ph*95*s
        fy=ground-max(0.0,math.cos(phase*math.pi*2+ (0 if side>0 else math.pi)))*46*s
        kx=cx+side*58*s+ph*52*s; ky=(hip_y+fy)/2+16*s
        legs.append((side,fx,fy,kx,ky,dark))
    for side,fx,fy,kx,ky,dark in sorted(legs,key=lambda L:not L[5]):
        col=(16,20,30) if dark else (24,30,44)
        # trouser: tapered shape hip->knee->ankle
        pts=path([((cx+side*66*s,hip_y-30*s),(cx+side*72*s,hip_y+90*s),(kx+34*s,ky-70*s),(kx+30*s,ky)),
                  ((kx+30*s,ky),(kx+26*s,ky+120*s),(fx+24*s,fy-120*s),(fx+22*s,fy-34*s)),
                  ((fx+22*s,fy-34*s),(fx-6*s,fy-30*s),(fx-26*s,fy-32*s),(fx-24*s,fy-40*s)),
                  ((fx-24*s,fy-40*s),(kx-30*s,ky+110*s),(kx-34*s,ky-60*s),(cx+side*6*s,hip_y-24*s)),
                  ((cx+side*6*s,hip_y-24*s),(cx+side*30*s,hip_y-44*s),(cx+side*52*s,hip_y-42*s),(cx+side*66*s,hip_y-30*s))])
        grad_poly(img,pts,tuple(min(255,c+16) for c in col),col)
        d=ImageDraw.Draw(img,'RGBA')
        # shoe: heel, sole, toe pointing away-down
        shoe=path([((fx-26*s,fy-38*s),(fx-30*s,fy-8*s),(fx-24*s,fy+2*s),(fx-8*s,fy+4*s)),
                   ((fx-8*s,fy+4*s),(fx+30*s,fy+8*s),(fx+66*s,fy+4*s),(fx+74*s,fy-6*s)),
                   ((fx+74*s,fy-6*s),(fx+60*s,fy-26*s),(fx+30*s,fy-40*s),(fx+8*s,fy-46*s)),
                   ((fx+8*s,fy-46*s),(fx-8*s,fy-50*s),(fx-22*s,fy-48*s),(fx-26*s,fy-38*s))])
        grad_poly(img,shoe,(38,30,26),(10,8,8))
        d=ImageDraw.Draw(img,'RGBA')
        d.line([(fx-24*s,fy+3*s),(fx+72*s,fy-5*s)],fill=(120,95,70,200),width=max(2,int(4*s)))
        d.arc([fx+6*s,fy-46*s,fx+62*s,fy-8*s],300,60,fill=(210,180,140,160),width=max(2,int(3*s)))
    # far arm (left, darker) swing opposite
    hands={}
    for side,dark in [(-1,True),(1,False)]:
        swing=math.sin(phase*math.pi*2+(math.pi if side>0 else 0))*46*s
        shx=cx+side*158*s; shy=sh_y+34*s
        ex=cx+side*196*s+swing*0.5; ey=sh_y+300*s
        hx=cx+side*188*s+swing; hy=sh_y+520*s
        hands[side]=(hx,hy)
        col=(13,18,28) if dark else (22,29,43)
        arm=path([((shx-side*44*s,shy-26*s),(shx+side*38*s,shy-6*s),(ex+side*40*s,ey-90*s),(ex+side*36*s,ey)),
                  ((ex+side*36*s,ey),(hx+side*34*s,hy-120*s),(hx+side*30*s,hy-44*s),(hx+side*26*s,hy-16*s)),
                  ((hx+side*26*s,hy-16*s),(hx-side*8*s,hy-8*s),(hx-side*30*s,hy-16*s),(hx-side*30*s,hy-44*s)),
                  ((hx-side*30*s,hy-44*s),(ex-side*34*s,ey-60*s),(shx-side*52*s,shy+90*s),(shx-side*44*s,shy-26*s))])
        grad_poly(img,arm,tuple(min(255,c+14) for c in col),col)
        d=ImageDraw.Draw(img,'RGBA')
        # cuff
        d.line([(hx-side*30*s,hy-30*s),(hx+side*27*s,hy-24*s)],fill=(225,220,205,255),width=max(3,int(13*s)))
        # hand: back of hand, fingers together tapering, thumb inner
        skin=(146,102,74) if dark else (176,128,92)
        hand=path([((hx-side*24*s,hy-18*s),(hx+side*24*s,hy-20*s),(hx+side*28*s,hy+26*s),(hx+side*20*s,hy+66*s)),
                   ((hx+side*20*s,hy+66*s),(hx+side*10*s,hy+92*s),(hx-side*2*s,hy+96*s),(hx-side*8*s,hy+78*s)),
                   ((hx-side*8*s,hy+78*s),(hx-side*26*s,hy+62*s),(hx-side*34*s,hy+30*s),(hx-side*30*s,hy+2*s)),
                   ((hx-side*30*s,hy+2*s),(hx-side*30*s,hy-12*s),(hx-side*28*s,hy-16*s),(hx-side*24*s,hy-18*s))])
        grad_poly(img,hand,tuple(min(255,c+22) for c in skin),skin)
        d=ImageDraw.Draw(img,'RGBA')
        for k in range(3): # finger separations, short ink lines at tips only
            fx2=hx+side*(12-k*11)*s
            d.line([(fx2,hy+58*s),(fx2-side*2*s,hy+84*s)],fill=(90,58,38,190),width=max(2,int(3*s)))
        # thumb
        d.line([(hx-side*24*s,hy+18*s),(hx-side*38*s,hy+52*s)],fill=skin+(255,),width=max(4,int(17*s)))
        ex0,ex1=sorted([hx-side*46*s,hx-side*30*s])
        d.ellipse([ex0,hy+44*s,ex1,hy+62*s],fill=skin+(255,))
    # coat body: long, flowing left hem, belted waist
    hem_wave=math.sin(phase*math.pi*2+1.2)*16*s
    coat=path([((cx-150*s,sh_y+10*s),(cx-120*s,sh_y-44*s),(cx+120*s,sh_y-44*s),(cx+150*s,sh_y+10*s)),
               ((cx+150*s,sh_y+10*s),(cx+172*s,sh_y+230*s),(cx+178*s,hip_y-40*s),(cx+164*s,hip_y+120*s)),
               ((cx+164*s,hip_y+120*s),(cx+168*s,ground-380*s),(cx+156*s,ground-318*s),(cx+132*s,ground-306*s)),
               ((cx+132*s,ground-306*s),(cx+52*s,ground-288*s),(cx-28*s,ground-296*s),(cx-88*s,ground-310*s)),
               ((cx-88*s,ground-310*s),(cx-200*s,ground-330*s+hem_wave),(cx-292*s,ground-382*s+hem_wave),(cx-306*s,ground-470*s+hem_wave)),
               ((cx-306*s,ground-470*s+hem_wave),(cx-238*s,hip_y+40*s),(cx-176*s,sh_y+250*s),(cx-150*s,sh_y+10*s))])
    grad_poly(img,coat,(34,44,62),(9,13,22))
    d=ImageDraw.Draw(img,'RGBA')
    # shadow plane left, mid plane centre-back seam, fold lines
    fold=path([((cx-150*s,sh_y+40*s),(cx-190*s,hip_y),(cx-250*s,ground-360*s+hem_wave),(cx-300*s,ground-398*s+hem_wave)),
               ((cx-300*s,ground-398*s+hem_wave),(cx-190*s,ground-300*s),(cx-110*s,hip_y+80*s),(cx-70*s,sh_y+60*s)),
               ((cx-70*s,sh_y+60*s),(cx-110*s,sh_y+40*s),(cx-135*s,sh_y+38*s),(cx-150*s,sh_y+40*s))])
    poly(d,fold,(7,10,17,190))

    hl=path([((cx+30*s,sh_y+20*s),(cx+120*s,sh_y+30*s),(cx+150*s,hip_y-80*s),(cx+140*s,hip_y+160*s)),
             ((cx+140*s,hip_y+160*s),(cx+90*s,ground-420*s),(cx+40*s,ground-330*s),(cx+10*s,ground-310*s)),
             ((cx+10*s,ground-310*s),(cx+16*s,hip_y),(cx+20*s,sh_y+160*s),(cx+30*s,sh_y+20*s))])
    poly(d,hl,(70,88,112,34))
    rng2=random.Random(31)
    for _ in range(130):
        px=cx+rng2.uniform(-150,150)*s; py=rng2.uniform(sh_y+20,ground-330*s)
        d.point((px,py),fill=(200,220,240,rng2.randint(50,150)))
    d.line([(cx,sh_y+30*s),(cx-4*s,hip_y-30*s)],fill=(52,66,88,200),width=max(2,int(4*s))) # back seam
    d.line([(cx-4*s,hip_y+150*s),(cx-8*s,ground-228*s)],fill=(5,7,12,255),width=max(3,int(7*s))) # vent
    for fx0,fx1 in [(-96,-150),(-40,-70),(70,96),(128,150)]:
        pts=bez((cx+fx0*s,hip_y+130*s),(cx+fx0*s,ground-420*s),(cx+fx1*s,ground-330*s),(cx+fx1*s,ground-238*s))
        d.line(pts,fill=(58,74,98,150),width=max(2,int(4*s)))
    # belt
    d.polygon([(cx-156*s,hip_y-58*s),(cx+158*s,hip_y-58*s),(cx+162*s,hip_y-14*s),(cx-160*s,hip_y-14*s)],fill=(8,11,18,255))
    d.line([(cx-156*s,hip_y-58*s),(cx+158*s,hip_y-58*s)],fill=(96,78,52,255),width=max(2,int(4*s)))
    d.rectangle([cx-34*s,hip_y-54*s,cx+34*s,hip_y-18*s],outline=(150,118,72,255),width=max(2,int(5*s)))
    # shoulder cape seam + rim light right (amber), left cyan edge
    rim=bez((cx+168*s,sh_y+10*s),(cx+198*s,sh_y+220*s),(cx+182*s,hip_y+80*s),(cx+186*s,ground-300*s))
    d.line(rim,fill=(255,178,92,235),width=max(3,int(6*s)))
    rim2=bez((cx-168*s,sh_y+10*s),(cx-198*s,sh_y+220*s),(cx-240*s,hip_y+40*s),(cx-312*s,ground-390*s+hem_wave))
    d.line(rim2,fill=(110,205,235,190),width=max(2,int(5*s)))

    # near arm OVER coat (right side, swinging)
    swing_r=math.sin(phase*math.pi*2+math.pi)*46*s
    shx,shy2=cx+132*s,sh_y+52*s
    ex2,ey2=cx+182*s+swing_r*0.5,sh_y+330*s
    hx2,hy2=cx+176*s+swing_r,sh_y+548*s
    arm2=path([((shx-38*s,shy2-30*s),(shx+44*s,shy2-8*s),(ex2+38*s,ey2-80*s),(ex2+34*s,ey2)),
               ((ex2+34*s,ey2),(hx2+32*s,hy2-110*s),(hx2+28*s,hy2-40*s),(hx2+24*s,hy2-14*s)),
               ((hx2+24*s,hy2-14*s),(hx2-10*s,hy2-6*s),(hx2-30*s,hy2-14*s),(hx2-30*s,hy2-42*s)),
               ((hx2-30*s,hy2-42*s),(ex2-32*s,ey2-50*s),(shx-46*s,shy2+80*s),(shx-38*s,shy2-30*s))])
    grad_poly(img,arm2,(36,46,64),(14,19,30))
    d=ImageDraw.Draw(img,'RGBA')
    d.line(bez((shx+40*s,shy2),(ex2+40*s,ey2-70*s),(hx2+34*s,hy2-90*s),(hx2+26*s,hy2-18*s)),fill=(255,178,92,210),width=max(2,int(5*s)))
    d.line([(hx2-30*s,hy2-28*s),(hx2+25*s,hy2-22*s)],fill=(225,220,205,255),width=max(3,int(12*s)))
    hand2=path([((hx2-23*s,hy2-16*s),(hx2+23*s,hy2-18*s),(hx2+27*s,hy2+26*s),(hx2+18*s,hy2+64*s)),
                ((hx2+18*s,hy2+64*s),(hx2+8*s,hy2+90*s),(hx2-4*s,hy2+94*s),(hx2-10*s,hy2+76*s)),
                ((hx2-10*s,hy2+76*s),(hx2-26*s,hy2+60*s),(hx2-32*s,hy2+28*s),(hx2-28*s,hy2)),
                ((hx2-28*s,hy2),(hx2-28*s,hy2-12*s),(hx2-26*s,hy2-15*s),(hx2-23*s,hy2-16*s))])
    grad_poly(img,hand2,(198,150,112),(160,112,78))
    d=ImageDraw.Draw(img,'RGBA')
    for k in range(3):
        fx2=hx2+(10-k*10)*s
        d.line([(fx2,hy2+56*s),(fx2-2*s,hy2+82*s)],fill=(95,60,38,190),width=max(2,int(3*s)))
    d.line([(hx2-22*s,hy2+16*s),(hx2-36*s,hy2+50*s)],fill=(172,124,88,255),width=max(4,int(16*s)))
    # neck + head back, ear hints
    d.polygon([(cx-34*s,sh_y-96*s),(cx+34*s,sh_y-96*s),(cx+42*s,sh_y-6*s),(cx-42*s,sh_y-6*s)],fill=(140,98,70,255))
    head=path([((cx-72*s,sh_y-150*s),(cx-74*s,sh_y-238*s),(cx-40*s,sh_y-282*s),(cx,sh_y-284*s)),
               ((cx,sh_y-284*s),(cx+44*s,sh_y-282*s),(cx+74*s,sh_y-236*s),(cx+72*s,sh_y-150*s)),
               ((cx+72*s,sh_y-150*s),(cx+66*s,sh_y-92*s),(cx+36*s,sh_y-66*s),(cx,sh_y-64*s)),
               ((cx,sh_y-64*s),(cx-38*s,sh_y-66*s),(cx-66*s,sh_y-94*s),(cx-72*s,sh_y-150*s))])
    grad_poly(img,head,(52,38,30),(24,18,16))  # hair back
    d=ImageDraw.Draw(img,'RGBA')
    for side in (-1,1):
        d.ellipse([cx+side*72*s-13*s,sh_y-168*s,cx+side*72*s+13*s,sh_y-118*s],fill=(164,116,82,255))
        d.arc([cx+side*72*s-8*s,sh_y-158*s,cx+side*72*s+8*s,sh_y-128*s],90,300,fill=(105,70,46,255),width=max(2,int(3*s)))
    # fedora: crown + brim ellipse, red band
    crown=path([((cx-86*s,sh_y-238*s),(cx-80*s,sh_y-348*s),(cx-46*s,sh_y-386*s),(cx-8*s,sh_y-378*s)),
                ((cx-8*s,sh_y-378*s),(cx+8*s,sh_y-398*s),(cx+30*s,sh_y-392*s),(cx+52*s,sh_y-372*s)),
                ((cx+52*s,sh_y-372*s),(cx+82*s,sh_y-344*s),(cx+88*s,sh_y-300*s),(cx+86*s,sh_y-238*s)),
                ((cx+86*s,sh_y-238*s),(cx+30*s,sh_y-222*s),(cx-30*s,sh_y-222*s),(cx-86*s,sh_y-238*s))])
    grad_poly(img,crown,(40,48,64),(13,17,27))
    d=ImageDraw.Draw(img,'RGBA')
    d.polygon([(cx-87*s,sh_y-272*s),(cx+87*s,sh_y-272*s),(cx+86*s,sh_y-236*s),(cx-86*s,sh_y-236*s)],fill=(158,24,34,255))
    d.ellipse([cx-168*s,sh_y-262*s,cx+168*s,sh_y-196*s],fill=(16,21,33,255))
    d.arc([cx-168*s,sh_y-262*s,cx+168*s,sh_y-196*s],15,165,fill=(255,178,92,220),width=max(2,int(5*s)))
    d.arc([cx-168*s,sh_y-262*s,cx+168*s,sh_y-196*s],195,345,fill=(110,205,235,170),width=max(2,int(4*s)))
    # red scarf: wrap + flowing tail to left (verlet-ish wave)
    wrap=path([((cx-96*s,sh_y-58*s),(cx-60*s,sh_y-112*s),(cx+70*s,sh_y-112*s),(cx+104*s,sh_y-52*s)),
               ((cx+104*s,sh_y-52*s),(cx+96*s,sh_y+6*s),(cx+40*s,sh_y+30*s),(cx-6*s,sh_y+28*s)),
               ((cx-6*s,sh_y+28*s),(cx-64*s,sh_y+24*s),(cx-100*s,sh_y-6*s),(cx-96*s,sh_y-58*s))])
    grad_poly(img,wrap,(196,32,42),(110,14,24))
    d=ImageDraw.Draw(img,'RGBA')
    w1=math.sin(scarf_wave)*26*s; w2=math.sin(scarf_wave+1.1)*38*s; w3=math.sin(scarf_wave+2.2)*30*s
    tail=path([((cx-70*s,sh_y-44*s),(cx-190*s,sh_y-70*s+w1),(cx-300*s,sh_y-40*s+w2),(cx-402*s,sh_y+6*s+w3)),
               ((cx-402*s,sh_y+6*s+w3),(cx-330*s,sh_y+34*s+w2),(cx-220*s,sh_y+44*s+w1),(cx-120*s,sh_y+30*s)),
               ((cx-120*s,sh_y+30*s),(cx-86*s,sh_y+16*s),(cx-70*s,sh_y-8*s),(cx-70*s,sh_y-44*s))])
    grad_poly(img,tail,(205,36,46),(118,16,26))
    d=ImageDraw.Draw(img,'RGBA')
    for k in range(4): # fringe
        fx0=cx-402*s+k*7*s; fy0=sh_y+6*s+w3+k*5*s
        d.line([(fx0,fy0),(fx0-30*s,fy0+22*s)],fill=(170,26,36,255),width=max(2,int(6*s)))
    foldl=bez((cx-90*s,sh_y-30*s),(cx-210*s,sh_y-44*s+w1),(cx-310*s,sh_y-16*s+w2),(cx-392*s,sh_y+8*s+w3))
    d.line(foldl,fill=(120,16,26,220),width=max(2,int(5*s)))
    d.line(bez((cx-80*s,sh_y-52*s),(cx-200*s,sh_y-72*s+w1),(cx-310*s,sh_y-44*s+w2),(cx-398*s,sh_y+2*s+w3)),
           fill=(255,120,120,190),width=max(2,int(4*s)))
    return hands

def hero(t=0.0,phase=0.13):
    img=Image.new('RGBA',(W,H),(0,0,0,255))
    city(img,t)
    detective(img,phase=phase,scarf_wave=t*2.2)
    rain(img,t)
    # vignette + grain
    vig=Image.new('L',(W,H),0); vd=ImageDraw.Draw(vig)
    vd.ellipse([-320,-420,W+320,H+420],fill=255)
    vig=vig.filter(ImageFilter.GaussianBlur(260))
    black=Image.new('RGBA',(W,H),(0,0,0,255))
    img=Image.composite(img,black,vig)
    return img.convert('RGB')

if __name__=='__main__':
    hero().save('output-legacy/detective-hero-v3.png')
    print('saved hero')

def envelope_closeup(p):
    """p 0..1: hand grips envelope, slides into coat pocket, withdraws."""
    global _ENV_BASE
    try: img=_ENV_BASE.copy()
    except NameError:
        _ENV_BASE=Image.new('RGBA',(W,H),(0,0,0,255)); city(_ENV_BASE,0.4); img=_ENV_BASE.copy()
    d=ImageDraw.Draw(img,'RGBA')
    d.rectangle([0,0,W,H],fill=(4,7,13,150))
    # coat torso side, big diagonal
    coat=path([((-80,300),(420,190),(880,260),(1140,520)),
               ((1140,520),(1180,1150),(1140,1680),(1080,1960)),
               ((1080,1960),(520,2020),(120,1980),(-60,1880)),
               ((-60,1880),(-110,1200),(-110,650),(-80,300))])
    grad_poly(img,coat,(36,47,66),(10,14,23))
    d=ImageDraw.Draw(img,'RGBA')
    for fx in (320,470,640,800):
        d.line(bez((fx,480),(fx-30,900),(fx-10,1350),(fx-40,1700)),fill=(62,78,102,130),width=6)
    d.line(bez((900,470),(960,900),(950,1350),(890,1720)),fill=(255,178,92,220),width=7)
    # pocket: welt + flap, lower right
    px,py=560,1240
    flap_lift=math.sin(min(max((p-0.42)/0.18,0),1)*math.pi)*46
    d.rounded_rectangle([px-190,py,px+210,py+330],radius=18,fill=(8,11,18,255),outline=(70,86,110,255),width=4)
    flap=path([((px-205,py-8),(px,py-44-flap_lift),(px+225,py-8),(px+215,py+64-flap_lift*0.4)),
               ((px+215,py+64-flap_lift*0.4),(px,py+96-flap_lift*0.4),(px-195,py+64-flap_lift*0.4),(px-205,py-8))])
    grad_poly(img,flap,(44,56,76),(16,22,34))
    d=ImageDraw.Draw(img,'RGBA')
    # envelope + hand motion keyframes
    # p: 0-0.35 approach from left, 0.35-0.7 slide down into pocket, 0.7-1 hand withdraws up-left
    def ease(t): return t*t*(3-2*t)
    if p<0.35:
        q=ease(p/0.35); ex,ey=230+q*320,700+q*300; hand_on=1.0
    elif p<0.7:
        q=ease((p-0.35)/0.35); ex,ey=550+q*10,1000+q*330; hand_on=1.0
    else:
        q=ease((p-0.7)/0.3); ex,ey=560,1330; hand_on=1.0-q
    ew,eh=510,330
    if p<0.78:  # envelope visible until mostly inside
        env=Image.new('RGBA',(ew+40,eh+40),(0,0,0,0)); ed=ImageDraw.Draw(env)
        ed.rounded_rectangle([20,20,ew+20,eh+20],radius=10,fill=(232,214,178,255),outline=(150,124,84,255),width=4)
        ed.line([(20,20),(ew/2+20,eh*0.58+20),(ew+20,20)],fill=(170,142,96,255),width=5)
        ed.ellipse([ew/2-6,eh*0.52,ew/2+46,eh*0.52+52],fill=(158,24,34,255))
        env=env.rotate(-4,expand=True,resample=Image.BICUBIC)
        # clip envelope below pocket mouth as it slides in
        img.alpha_composite(env,(int(ex-ew/2-20),int(ey-eh/2-20)))
        if p>0.35:
            d=ImageDraw.Draw(img,'RGBA')
            d.rectangle([px-190,py+70,px+210,py+330],fill=(8,11,18,255))
            d.rounded_rectangle([px-190,py,px+210,py+330],radius=18,outline=(70,86,110,255),width=4)
            flap2=path([((px-205,py-8),(px,py-44-flap_lift),(px+225,py-8),(px+215,py+64-flap_lift*0.4)),
                        ((px+215,py+64-flap_lift*0.4),(px,py+96-flap_lift*0.4),(px-195,py+64-flap_lift*0.4),(px-205,py-8))])
            grad_poly(img,flap2,(44,56,76),(16,22,34))
            d=ImageDraw.Draw(img,'RGBA')
    # sleeve + hand gripping top edge of envelope
    if hand_on>0.02:
        hx=ex+40-(1-hand_on)*260; hy=ey-eh/2-6-(1-hand_on)*330
        sleeve=path([((hx-330,hy-430),(hx-120,hy-300),(hx-40,hy-150),(hx-26,hy-40)),
                     ((hx-26,hy-40),(hx+70,hy-30),(hx+96,hy-90),(hx+70,hy-190)),
                     ((hx+70,hy-190),(hx+40,hy-330),(hx-60,hy-470),(hx-190,hy-540)),
                     ((hx-190,hy-540),(hx-280,hy-500),(hx-320,hy-470),(hx-330,hy-430))])
        grad_poly(img,sleeve,(38,49,68),(13,18,29))
        d=ImageDraw.Draw(img,'RGBA')
        d.line([(hx-30,hy-52),(hx+66,hy-44)],fill=(225,220,205,255),width=20)
        # palm over envelope top
        palm=path([((hx-58,hy-46),(hx+62,hy-52),(hx+92,hy+6),(hx+76,hy+58)),
                   ((hx+76,hy+58),(hx+20,hy+84),(hx-40,hy+78),(hx-66,hy+34)),
                   ((hx-66,hy+34),(hx-78,hy-6),(hx-72,hy-34),(hx-58,hy-46))])
        grad_poly(img,palm,(202,154,114),(164,116,80))
        d=ImageDraw.Draw(img,'RGBA')
        # four fingers wrapping down front of envelope, together, tapered
        for k in range(4):
            fx=hx-52+k*46; fl=168-k*12
            fing=path([((fx-20,hy+38),(fx+20,hy+38),(fx+16,hy+fl-26),(fx+8,hy+fl)),
                       ((fx+8,hy+fl),(fx-2,hy+fl+12),(fx-12,hy+fl+2),(fx-15,hy+fl-30)),
                       ((fx-15,hy+fl-30),(fx-16,hy+70),(fx-16,hy+50),(fx-15,hy+38))])
            grad_poly(img,fing,(206,158,118),(170,122,86))
            d=ImageDraw.Draw(img,'RGBA')
            d.ellipse([fx-9,hy+fl-16,fx+9,hy+fl+4],fill=(226,196,170,255))  # nail
            d.line([(fx-14,hy+66),(fx+14,hy+66)],fill=(120,80,52,170),width=3)  # knuckle crease
        # thumb pressing left side
        thumb=path([((hx-62,hy+6),(hx-30,hy-2),(hx-16,hy+44),(hx-26,hy+96)),
                    ((hx-26,hy+96),(hx-44,hy+118),(hx-66,hy+104),(hx-74,hy+64)),
                    ((hx-74,hy+64),(hx-80,hy+30),(hx-74,hy+12),(hx-62,hy+6))])
        grad_poly(img,thumb,(198,150,112),(162,114,80))
        d=ImageDraw.Draw(img,'RGBA')
    rain(img,0.4,n=150)
    vig=Image.new('L',(W,H),0); ImageDraw.Draw(vig).ellipse([-320,-420,W+320,H+420],fill=255)
    vig=vig.filter(ImageFilter.GaussianBlur(260))
    img=Image.composite(img,Image.new('RGBA',(W,H),(0,0,0,255)),vig)
    return img.convert('RGB')

def make_video():
    import subprocess, os
    os.makedirs('/tmp/v3frames',exist_ok=True)
    fps=30; frames=[]
    bases=[]
    for k in range(30):
        b=Image.new('RGBA',(W,H),(0,0,0,255)); city(b,k/30); bases.append(b)
    for i in range(120):  # walk 4s
        t=i/fps
        img=bases[i%30].copy()
        detective(img,phase=(t*0.85)%1.0,scarf_wave=t*2.4)
        rain(img,t)
        vig=Image.new('L',(W,H),0); ImageDraw.Draw(vig).ellipse([-320,-420,W+320,H+420],fill=255)
        vig=vig.filter(ImageFilter.GaussianBlur(260))
        img=Image.composite(img,Image.new('RGBA',(W,H),(0,0,0,255)),vig)
        frames.append(img.convert('RGB'))
    for i in range(135):  # envelope 4.5s
        frames.append(envelope_closeup(i/134))
    for i,f in enumerate(frames):
        f.save(f'/tmp/v3frames/{i:04d}.png')
    subprocess.run(['ffmpeg','-y','-framerate','30','-i','/tmp/v3frames/%04d.png',
                    '-c:v','libx264','-pix_fmt','yuv420p','-crf','18','-movflags','+faststart',
                    'output-legacy/detective-rig-test-v3.mp4'],
                   check=True,capture_output=True)
    print('video',len(frames))

def make_sheet():
    sheet=Image.new('RGB',(1800,2400),(7,11,20)); d=ImageDraw.Draw(sheet)
    try:
        f1=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',54)
        f2=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',34)
    except: f1=f2=ImageFont.load_default()
    d.text((60,44),'XSX STUDIO DETECTIVE — V3 SILHOUETTE',font=f1,fill=(240,238,230))
    d.text((60,116),'back-view hero · walk · envelope into pocket',font=f2,fill=(150,170,200))
    hero_im=hero(); sheet.paste(hero_im.resize((560,996)),(60,180))
    d.text((60,1196),'HERO',font=f2,fill=(255,178,92))
    for k,ph in enumerate([0.0,0.25,0.5,0.75]):
        im=Image.new('RGBA',(W,H),(0,0,0,255)); city(im,ph)
        detective(im,phase=ph,scarf_wave=ph*6)
        sheet.paste(im.convert('RGB').resize((270,480)),(680+k*275,180))
    d.text((680,680),'WALK CYCLE',font=f2,fill=(255,178,92))
    for k,p in enumerate([0.18,0.52,0.86]):
        sheet.paste(envelope_closeup(p).resize((360,640)),(680+k*375,760))
    d.text((680,1420),'ENVELOPE INTO POCKET',font=f2,fill=(255,178,92))
    sheet.paste(hero_im.resize((420,747)),(60,1300))
    sheet.save('output-legacy/detective-character-sheet-v3.png')
    print('sheet')
