#!/usr/bin/env python3
"""XSX Studio detective rig v2 — constructed anatomy, code-drawn only.

Built from ~/workspace/animation-study/detective-anatomy-study.md
(7.5-head proportions, Loomis face thirds, palm-wedge hand, heel/arch/toe
shoe, Richard Williams contact-down-passing-up walk, run flight phase).

Usage:
  python3 detective_rig.py sheet   -> detective-character-sheet.png
  python3 detective_rig.py frames  -> /tmp/rig_qc/*.png (QC stills)
  python3 detective_rig.py video   -> detective-rig-test.mp4 (via ffmpeg)
"""
import math, os, subprocess, sys
from PIL import Image, ImageDraw, ImageFont

# ---------- palette ----------
INK      = (10, 14, 28)
COAT     = (22, 30, 52)
COAT_FAR = (14, 19, 36)
COAT_LIT = (38, 50, 82)
SHIRT    = (226, 220, 205)
TIE      = (120, 30, 38)
SKIN     = (216, 164, 124)
SKIN_SH  = (178, 126, 88)
SKIN_FAR = (150, 106, 74)
HAIR     = (26, 20, 18)
HAT      = (16, 18, 30)
HAT_BAND = (140, 36, 44)
SCARF    = (196, 38, 48)
SCARF_SH = (138, 24, 34)
TROUSER  = (48, 54, 74)
TROUSER_FAR = (32, 36, 54)
SHOE     = (52, 34, 26)
SHOE_FAR = (36, 24, 19)
SOLE     = (18, 14, 12)
RIM      = (251, 191, 36)
NEON_R   = (239, 68, 68)
NEON_A   = (251, 191, 36)
NEON_C   = (103, 232, 249)

FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_R = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

def font(sz, bold=True):
    return ImageFont.truetype(FONT_B if bold else FONT_R, int(sz))

# ---------- helpers ----------
def lerp(a, b, t): return a + (b - a) * t

def key_interp(keys, s):
    """keys: sorted [(s, value...)]; cosine-eased interpolation, wraps."""
    s = s % 1.0
    for i in range(len(keys)):
        s0, v0 = keys[i][0], keys[i][1:]
        s1, v1 = keys[(i + 1) % len(keys)][0], keys[(i + 1) % len(keys)][1:]
        span = (s1 - s0) % 1.0
        if span == 0: span = 1.0
        d = (s - s0) % 1.0
        if d <= span:
            t = d / span
            t = 0.5 - 0.5 * math.cos(math.pi * t)
            return tuple(lerp(a, b, t) for a, b in zip(v0, v1))
    return keys[0][1:]

def rot(p, ang):
    c, s = math.cos(ang), math.sin(ang)
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c)

def capsule(d, a, b, w0, w1, fill):
    """Tapered limb segment a->b with widths w0 at a, w1 at b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1
    nx, ny = -dy / L, dx / L
    pts = [(a[0] + nx * w0 / 2, a[1] + ny * w0 / 2),
           (b[0] + nx * w1 / 2, b[1] + ny * w1 / 2),
           (b[0] - nx * w1 / 2, b[1] - ny * w1 / 2),
           (a[0] - nx * w0 / 2, a[1] - ny * w0 / 2)]
    d.polygon(pts, fill=fill)
    d.ellipse([a[0] - w0/2, a[1] - w0/2, a[0] + w0/2, a[1] + w0/2], fill=fill)
    d.ellipse([b[0] - w1/2, b[1] - w1/2, b[0] + w1/2, b[1] + w1/2], fill=fill)

def ik_knee(hip, ankle, l1, l2):
    """2-bone IK, knee bends forward (+x)."""
    dx, dy = ankle[0] - hip[0], ankle[1] - hip[1]
    dist = min(math.hypot(dx, dy), (l1 + l2) * 0.999)
    ang = math.atan2(dy, dx)
    cos_a = max(-1, min(1, (l1*l1 + dist*dist - l2*l2) / (2 * l1 * dist)))
    a = ang - math.acos(cos_a)   # knee forward of hip-ankle line
    return (hip[0] + l1 * math.cos(a), hip[1] + l1 * math.sin(a))

# ---------- hand ----------
def draw_hand(d, wrist, ang, H, curl=0.35, fist=False, skin=SKIN, flip=1):
    """Palm wedge + thenar mound + 4 segmented fingers + opposed thumb.
    ang = direction fingers point (radians, screen coords)."""
    hl = 0.75 * H                      # hand length ~0.75 head
    palm_l, palm_w = 0.52 * hl, 0.42 * hl
    u = (math.cos(ang), math.sin(ang))             # along hand
    v = (-math.sin(ang) * flip, math.cos(ang) * flip)  # across palm
    def P(a, b): return (wrist[0] + u[0]*a + v[0]*b, wrist[1] + u[1]*a + v[1]*b)
    # palm wedge: narrow wrist -> wide knuckles, knuckle arc
    pts = [P(0, -palm_w*0.30), P(palm_l*0.55, -palm_w*0.52),
           P(palm_l, -palm_w*0.46), P(palm_l*1.06, -palm_w*0.15),
           P(palm_l*1.08, palm_w*0.12), P(palm_l, palm_w*0.44),
           P(palm_l*0.5, palm_w*0.52), P(0, palm_w*0.30)]
    d.polygon(pts, fill=skin)
    # thenar (thumb) mound
    mound = [P(palm_l*0.05, palm_w*0.28), P(palm_l*0.55, palm_w*0.62),
             P(palm_l*0.85, palm_w*0.40), P(palm_l*0.45, palm_w*0.05)]
    d.polygon(mound, fill=skin)
    # fingers: index..little, middle longest, knuckle arc offsets
    flens = [0.86, 1.0, 0.92, 0.68]
    offs  = [-0.36, -0.12, 0.12, 0.34]
    base_arc = [0.0, 0.05, 0.02, -0.08]
    fw = 0.105 * hl
    for i in range(4):
        total = (hl - palm_l) * flens[i]
        segs = [0.44, 0.32, 0.24]
        p = P(palm_l + base_arc[i]*hl, offs[i]*palm_w)
        a = ang + (offs[i] * 0.18) * flip
        bend = (2.7 if fist else 0.95 * curl)
        for j, sf in enumerate(segs):
            seg = total * sf * (0.58 if fist else 1.0)
            q = (p[0] + math.cos(a)*seg, p[1] + math.sin(a)*seg)
            capsule(d, p, q, fw*(1-0.16*j), fw*(0.86-0.16*j), skin)
            if j < 2:  # knuckle crease
                d.line([(q[0]-fw*0.3, q[1]), (q[0]+fw*0.3, q[1])],
                       fill=(150,104,70), width=max(1,int(0.012*H)))
            if j == 2 and not fist:  # nail
                nr = fw*0.30
                d.ellipse([q[0]-nr, q[1]-nr*0.7, q[0]+nr, q[1]+nr*0.7],
                          fill=(238,205,185))
            p = q
            a += bend * (0.55 + 0.3*j) * flip * -1 * -1  # curl toward palm
            a = ang + (offs[i]*0.18)*flip + bend*(0.55*j + 0.35*j*j)
    # thumb: 2 segments + base, opposed, real notch from index
    p = P(palm_l*0.42, palm_w*0.52)
    a = ang + 0.72 * flip
    for j, sf in enumerate([0.30, 0.24]):
        seg = hl * sf * (0.7 if fist else 1.0)
        q = (p[0] + math.cos(a)*seg, p[1] + math.sin(a)*seg)
        capsule(d, p, q, fw*1.25*(1-0.15*j), fw*1.05*(1-0.15*j), skin)
        p = q
        a -= (0.9 if fist else 0.45) * flip

# ---------- shoe ----------
def draw_shoe(d, ankle, pitch, H, fill=SHOE):
    """Heel block + arch + toe box + sole. pitch>0 toe down."""
    # local coords in H units, u forward, v down from ankle
    upper = [(-0.16,-0.10),(0.10,-0.12),(0.24,0.02),(0.44,0.13),(0.64,0.19),
             (0.74,0.26),(0.73,0.33),(0.40,0.34),(0.05,0.30),(-0.10,0.34),
             (-0.30,0.34),(-0.33,0.16),(-0.30,0.02)]
    def T(p):
        x, y = rot((p[0]*H, p[1]*H), pitch)
        return (ankle[0]+x, ankle[1]+y)
    d.polygon([T(p) for p in upper], fill=fill)
    # sole strip with arch lift
    sole = [(-0.33,0.30),(-0.10,0.30),(0.08,0.265),(0.42,0.30),(0.73,0.30),
            (0.74,0.36),(-0.32,0.36)]
    d.polygon([T(p) for p in sole], fill=SOLE)
    # heel block
    heel = [(-0.33,0.30),(-0.12,0.30),(-0.13,0.38),(-0.32,0.38)]
    d.polygon([T(p) for p in heel], fill=SOLE)
    # toe-cap seam + lace hint
    d.line([T((0.46,0.13)), T((0.50,0.30))], fill=SOLE, width=max(2,int(0.016*H)))
    d.line([T((-0.20,0.02)), T((0.10,-0.04)), T((0.42,0.10))],
           fill=(128,92,66), width=max(2,int(0.02*H)), joint="curve")  # sheen
    for i in range(6):  # sole stitching
        u0 = -0.26 + i*0.17
        d.line([T((u0,0.325)), T((u0+0.08,0.325))], fill=(190,170,140),
               width=max(1,int(0.012*H)))
    for i in range(3):
        u0 = 0.14 + i*0.09
        d.line([T((u0,-0.02+i*0.045)), T((u0+0.07,0.03+i*0.045))],
               fill=(200,190,175), width=max(2,int(0.014*H)))

# ---------- face / head ----------
def draw_head(d, crown, H, nod=0.0, blink=0.0, hat=True):
    """Constructed profile facing right. crown = top of skull.
    Thirds: brow .40H, nose base .70H, chin 1.0H. Eye halfway."""
    # profile polygon (x right, y down, H units from crown centre)
    prof = [(-0.05,0.00),(0.16,0.04),(0.27,0.16),(0.315,0.32),   # forehead
            (0.345,0.40),                                        # brow ridge
            (0.30,0.47),                                         # eye socket
            (0.345,0.53),(0.44,0.63),(0.475,0.68),               # nose bridge->tip
            (0.40,0.725),(0.345,0.72),                           # nostril notch
            (0.335,0.765),(0.375,0.80),                          # philtrum, upper lip
            (0.335,0.845),                                       # mouth line
            (0.365,0.885),(0.335,0.93),                          # lower lip
            (0.345,0.985),(0.24,1.02),(0.02,1.03),               # chin, jaw underside
            (-0.17,0.92),                                        # jaw corner
            (-0.26,0.78),(-0.345,0.58),(-0.36,0.36),(-0.30,0.16),(-0.18,0.04)]
    def T(p):
        x, y = rot((p[0]*H, p[1]*H), nod)
        return (crown[0]+x, crown[1]+y)
    # neck first (nearly jaw width)
    neck = [T((-0.16,0.84)), T((0.06,0.97)), T((0.09,1.22)), T((-0.19,1.22))]
    d.polygon(neck, fill=SKIN_SH)
    d.polygon([T(p) for p in prof], fill=SKIN)
    # jaw shadow plane
    d.polygon([T((-0.17,0.92)), T((0.02,1.03)), T((0.24,1.02)),
               T((0.10,0.90)), T((-0.08,0.84))], fill=SKIN_SH)
    # temple + cheek shading planes (form, not flat fill)
    d.polygon([T((-0.30,0.18)), T((-0.05,0.30)), T((-0.02,0.55)),
               T((-0.24,0.72)), T((-0.34,0.50))], fill=(196,142,102))
    d.polygon([T((0.05,0.58)), T((0.27,0.62)), T((0.20,0.80)),
               T((-0.02,0.82))], fill=(202,150,108))
    d.polygon([T((0.30,0.53)), T((0.44,0.63)), T((0.40,0.725)),
               T((0.28,0.68))], fill=(190,134,94))  # nose side shadow
    # cheek plane hint
    d.line([T((0.28,0.60)), T((0.10,0.78))], fill=SKIN_SH, width=max(2,int(0.02*H)))
    # ear: brow line (0.40) to nose base (0.70), behind jaw corner
    ear_c = T((-0.13,0.555))
    ew, eh = 0.085*H, 0.155*H
    d.ellipse([ear_c[0]-ew, ear_c[1]-eh, ear_c[0]+ew, ear_c[1]+eh],
              fill=SKIN, outline=SKIN_SH, width=max(2,int(0.018*H)))
    d.arc([ear_c[0]-ew*0.55, ear_c[1]-eh*0.6, ear_c[0]+ew*0.55, ear_c[1]+eh*0.45],
          start=300, end=140, fill=SKIN_SH, width=max(2,int(0.018*H)))
    # hair: back mass + sideburn in front of ear
    hair = [(-0.36,0.40),(-0.345,0.20),(-0.24,0.05),(0.05,0.0),(0.20,0.06),
            (0.10,0.16),(-0.05,0.20),(-0.16,0.34),(-0.10,0.52),(-0.20,0.66),
            (-0.27,0.60)]
    d.polygon([T(p) for p in hair], fill=HAIR)
    # brow (strong, noir)
    d.line([T((0.13,0.415)), T((0.335,0.40))], fill=HAIR, width=max(3,int(0.045*H)))
    # eye: almond in socket, iris forward, lid line; blink scales height
    eye_c = T((0.235,0.50))
    ew2, eh2 = 0.068*H, 0.033*H*(1-blink*0.9)
    d.ellipse([eye_c[0]-ew2, eye_c[1]-eh2, eye_c[0]+ew2, eye_c[1]+eh2], fill=(240,238,232))
    if blink < 0.7:
        ir = 0.027*H
        d.ellipse([eye_c[0]+0.02*H-ir, eye_c[1]-ir, eye_c[0]+0.02*H+ir, eye_c[1]+ir],
                  fill=(40,30,24))
    d.arc([eye_c[0]-ew2, eye_c[1]-eh2*1.5, eye_c[0]+ew2, eye_c[1]+eh2*1.5],
          start=180, end=355, fill=HAIR, width=max(2,int(0.02*H)))
    # nostril + mouth line
    d.ellipse([T((0.375,0.70))[0]-0.018*H, T((0.375,0.70))[1]-0.014*H,
               T((0.375,0.70))[0]+0.018*H, T((0.375,0.70))[1]+0.014*H], fill=SKIN_SH)
    d.polygon([T((0.30,0.80)), T((0.375,0.815)), T((0.365,0.885)),
               T((0.30,0.90))], fill=(168,96,82))  # lips
    d.line([T((0.27,0.845)), T((0.34,0.845))], fill=(110,60,50),
           width=max(2,int(0.022*H)))
    # rim light down the profile front
    rim_pts = [T(p) for p in [(0.315,0.32),(0.345,0.40),(0.44,0.63),
                              (0.475,0.68),(0.375,0.80),(0.345,0.985)]]
    d.line(rim_pts, fill=RIM, width=max(2,int(0.022*H)), joint="curve")
    if hat:
        # fedora: crown trapezoid with pinch, brim tilted, sits above brow
        tilt = -0.06 + nod
        def HT(p):
            x, y = rot((p[0]*H, p[1]*H), tilt)
            return (crown[0]+x, crown[1]+y)
        brim_y = 0.30
        d.polygon([HT((-0.34,brim_y-0.38)), HT((0.30,brim_y-0.42)),
                   HT((0.36,brim_y)), HT((-0.38,brim_y))], fill=HAT)
        d.polygon([HT((-0.365,brim_y-0.09)), HT((0.35,brim_y-0.09)),
                   HT((0.36,brim_y)), HT((-0.38,brim_y))], fill=HAT_BAND)
        # crown pinch highlight
        d.line([HT((-0.05,brim_y-0.32)), HT((0.02,brim_y-0.12))],
               fill=(52,58,84), width=max(2,int(0.03*H)))
        # brim ellipse
        bc = HT((0.0,brim_y+0.015))
        bw, bh = 0.64*H, 0.09*H
        d.ellipse([bc[0]-bw, bc[1]-bh, bc[0]+bw, bc[1]+bh], fill=HAT)
        d.arc([bc[0]-bw, bc[1]-bh, bc[0]+bw, bc[1]+bh], start=300, end=80,
              fill=RIM, width=max(2,int(0.02*H)))

# ---------- gait ----------
WALK_FOOT = [  # s, fx(H), ankle height(H), pitch deg (toe down +)
    (0.00,  0.95, 0.36, -20),   # contact: heel strike, toe up
    (0.16,  0.68, 0.28,   0),   # down: foot flat, weight absorbed
    (0.42, -0.08, 0.28,   0),   # passing: under body
    (0.62, -0.62, 0.40,  30),   # up: heel raised
    (0.78, -0.95, 0.50,  48),   # toe-off
    (0.90, -0.18, 0.92,  12),   # swing through, toe trailing down
]
WALK_BOB = [(0.0,0.0),(0.16,-0.075),(0.42,0.01),(0.62,0.06),(0.78,0.02)]
RUN_FOOT = [
    (0.00,  0.55, 0.32, -10),   # contact under body
    (0.15,  0.08, 0.27,   6),   # down, knee bent deep
    (0.35, -0.85, 0.55,  42),   # push-off
    (0.55, -1.15, 1.05,  25),   # flight, leg trailing
    (0.75,  0.15, 1.40,   5),   # knee drive
    (0.90,  0.80, 0.75, -14),   # reach
]
RUN_BOB = [(0.0,-0.02),(0.15,-0.10),(0.35,0.10),(0.55,0.20),(0.75,0.06),(0.9,0.0)]

THIGH, SHIN, ANKLE_H = 1.70, 1.65, 0.28
UPPER, FORE = 1.15, 1.05
TORSO = 2.30

def leg_pose(mode, s):
    keys = WALK_FOOT if mode == "walk" else RUN_FOOT
    return key_interp(keys, s)

def draw_leg(d, hip, ground_y, H, mode, s, far=False):
    fx, ah, pitch = leg_pose(mode, s)
    ankle = (hip[0] + fx*H, ground_y - ah*H)
    knee = ik_knee(hip, ankle, THIGH*H, SHIN*H)
    col = TROUSER_FAR if far else TROUSER
    capsule(d, hip, knee, 0.54*H, 0.34*H, col)          # thigh taper
    capsule(d, knee, ankle, 0.33*H, 0.19*H, col)       # shin taper, calf
    # trouser cuff
    cuff = (ankle[0] + (knee[0]-ankle[0])*0.10, ankle[1] + (knee[1]-ankle[1])*0.10)
    capsule(d, cuff, ankle, 0.23*H, 0.21*H, col)
    d.line([knee, ankle], fill=(58,64,86) if not far else (40,44,62),
           width=max(2,int(0.018*H)))  # crease / calf light
    draw_shoe(d, ankle, math.radians(pitch), H, SHOE_FAR if far else SHOE)
    return ankle, knee

def draw_arm(d, shoulder, H, swing_deg, elbow_deg, far=False, fist=False, curl=0.35):
    """swing from straight-down, + forward. elbow bend forward."""
    a1 = math.radians(90 - swing_deg)
    elbow = (shoulder[0] + UPPER*H*math.cos(a1), shoulder[1] + UPPER*H*math.sin(a1))
    a2 = math.radians(90 - swing_deg - elbow_deg)
    wrist = (elbow[0] + FORE*H*math.cos(a2), elbow[1] + FORE*H*math.sin(a2))
    col = COAT_FAR if far else COAT
    capsule(d, shoulder, elbow, 0.46*H, 0.32*H, col)
    capsule(d, elbow, wrist, 0.31*H, 0.21*H, col)
    # shirt cuff
    cuff = (wrist[0] + (elbow[0]-wrist[0])*0.09, wrist[1] + (elbow[1]-wrist[1])*0.09)
    capsule(d, cuff, wrist, 0.235*H, 0.225*H, SHIRT if not far else (170,164,150))
    hand_ang = a2 + math.radians(6)
    draw_hand(d, wrist, hand_ang, H, curl=curl, fist=fist,
              skin=SKIN_FAR if far else SKIN, flip=1)
    return wrist

def draw_leg_target(d, hip, ground_y, H, fx, far=False):
    ankle = (hip[0] + fx*H, ground_y - ANKLE_H*H)
    knee = ik_knee(hip, ankle, THIGH*H, SHIN*H)
    col = TROUSER_FAR if far else TROUSER
    capsule(d, hip, knee, 0.54*H, 0.34*H, col)
    capsule(d, knee, ankle, 0.33*H, 0.19*H, col)
    d.line([knee, ankle], fill=(58,64,86) if not far else (40,44,62),
           width=max(2,int(0.018*H)))
    draw_shoe(d, ankle, 0.0, H, SHOE_FAR if far else SHOE)

def draw_detective(d, cx, ground_y, H, mode="idle", phase=0.0, t=0.0,
                   blink=0.0, arm_override=None):
    """Full figure facing right. cx = hip x, ground_y = floor line."""
    p = phase % 1.0
    if mode == "walk":
        bob = key_interp(WALK_BOB + [(1.0, 0.0)], p)[0] + \
              key_interp(WALK_BOB + [(1.0, 0.0)], p + 0.5)[0]
        bob *= 0.62
        lean = math.radians(4)
    elif mode == "run":
        bob = (key_interp(RUN_BOB + [(1.0, -0.02)], p)[0] +
               key_interp(RUN_BOB + [(1.0, -0.02)], p + 0.5)[0]) * 0.62
        lean = math.radians(13)
    else:
        bob = 0.012 * math.sin(t * 1.6)          # breathing settle
        lean = math.radians(1.5)
    hip = (cx, ground_y - (ANKLE_H + THIGH + SHIN - 0.06) * H + bob * H)
    # shoulder from hip along leaned torso
    squash = max(0.0, -bob) * 0.55   # subtle squash on down poses
    sh_dir = (math.sin(lean), -math.cos(lean))
    shoulder = (hip[0] + sh_dir[0]*TORSO*H, hip[1] + sh_dir[1]*(TORSO-squash)*H)
    breath = 0.02*H*math.sin(t*1.6) if mode == "idle" else 0.0

    # ---- far limbs (behind coat) ----
    if mode in ("walk", "run"):
        draw_leg(d, (hip[0]-0.05*H, hip[1]), ground_y, H, mode, p + 0.5, far=True)
    else:
        draw_leg_target(d, (hip[0]-0.05*H, hip[1]), ground_y, H, -0.34, far=True)

    # ---- near leg ----
    if mode in ("walk", "run"):
        draw_leg(d, hip, ground_y, H, mode, p, far=False)
    else:
        draw_leg_target(d, hip, ground_y, H, 0.30, far=False)

    # ---- coat: torso mass, waist, flared hem, fluttering tail ----
    flutter = math.sin((p if mode != "idle" else t*0.35) * math.pi*4 - 1.2)
    tail_back = (0.55 if mode == "run" else 0.30 if mode == "walk" else 0.12) * H
    hem_y = hip[1] + 1.05*H
    chest = (shoulder[0] + 0.40*H + breath, shoulder[1] + 0.55*H)
    coat = [
        (shoulder[0]-0.46*H, shoulder[1]-0.05*H),
        (shoulder[0]+0.38*H, shoulder[1]-0.02*H),
        chest,
        (hip[0]+0.42*H, hip[1]+0.15*H),
        (hip[0]+0.52*H, hem_y),                                   # front hem
        (hip[0]+0.05*H, hem_y+0.10*H),
        (hip[0]-0.30*H - tail_back*0.4, hem_y + 0.16*H + flutter*0.05*H),
        (hip[0]-0.62*H - tail_back, hem_y - 0.25*H + flutter*0.10*H),  # tail tip
        (hip[0]-0.48*H - tail_back*0.5, hip[1]+0.10*H),
        (hip[0]-0.52*H, shoulder[1]+0.75*H),
    ]
    d.polygon(coat, fill=COAT)
    # coat front opening: shirt + tie V
    d.polygon([(shoulder[0]+0.16*H, shoulder[1]+0.02*H),
               (shoulder[0]+0.34*H, shoulder[1]+0.30*H),
               (hip[0]+0.30*H, hip[1]+0.05*H),
               (hip[0]+0.10*H, hip[1]-0.25*H)], fill=SHIRT)
    d.polygon([(shoulder[0]+0.22*H, shoulder[1]+0.10*H),
               (shoulder[0]+0.30*H, shoulder[1]+0.12*H),
               (hip[0]+0.24*H, hip[1]-0.30*H),
               (hip[0]+0.17*H, hip[1]-0.30*H)], fill=TIE)
    # lapel + rim on coat front edge
    d.line([(shoulder[0]+0.30*H, shoulder[1]-0.02*H), chest,
            (hip[0]+0.34*H, hip[1]+0.15*H), (hip[0]+0.44*H, hem_y)],
           fill=RIM, width=max(2, int(0.022*H)), joint="curve")
    # cloth shading: back shadow plane + fold lines following flutter
    d.polygon([(shoulder[0]-0.46*H, shoulder[1]-0.05*H),
               (hip[0]-0.52*H, shoulder[1]+0.75*H),
               (hip[0]-0.62*H-tail_back, hem_y-0.25*H+flutter*0.10*H),
               (hip[0]-0.30*H-tail_back*0.4, hem_y+0.16*H+flutter*0.05*H),
               (hip[0]-0.18*H, hip[1]+0.2*H),
               (shoulder[0]-0.20*H, shoulder[1]+0.6*H)], fill=(16,22,42))
    for i, fx in enumerate([-0.34, -0.12, 0.14]):
        sway = flutter*0.06*H*(i+1)/3
        d.line([(shoulder[0]+fx*H, shoulder[1]+0.85*H),
                (hip[0]+fx*H+sway, hip[1]+0.55*H),
                (hip[0]+(fx+0.06)*H+sway*1.6, hem_y-0.04*H)],
               fill=(46,58,92), width=max(2,int(0.02*H)), joint="curve")
    # collar + buttons
    d.polygon([(shoulder[0]-0.30*H, shoulder[1]-0.16*H),
               (shoulder[0]+0.34*H, shoulder[1]-0.10*H),
               (shoulder[0]+0.22*H, shoulder[1]+0.28*H),
               (shoulder[0]-0.18*H, shoulder[1]+0.24*H)], fill=(30,40,68))
    for i in range(3):
        bx, by = hip[0]+0.36*H, hip[1]-0.55*H+i*0.42*H
        d.ellipse([bx-0.035*H, by-0.035*H, bx+0.035*H, by+0.035*H],
                  fill=(196,170,110))
    # belt / waist seam + pocket
    d.line([(hip[0]-0.50*H, hip[1]-0.05*H), (hip[0]+0.40*H, hip[1]-0.05*H)],
           fill=COAT_LIT, width=max(2, int(0.03*H)))
    d.line([(hip[0]+0.02*H, hip[1]+0.42*H), (hip[0]+0.30*H, hip[1]+0.36*H)],
           fill=COAT_LIT, width=max(2, int(0.025*H)))

    # ---- arms ----
    if arm_override:
        near_swing, near_elbow, fist, curl = arm_override
        far_swing, far_elbow = -8, 18
    elif mode == "walk":
        near_swing = -27 * math.cos(2*math.pi*p)      # opposite near leg
        near_elbow = 14 + 12 * max(0, math.sin(2*math.pi*p - 0.6))
        far_swing = 27 * math.cos(2*math.pi*p)
        far_elbow = 14 + 12 * max(0, -math.sin(2*math.pi*p - 0.6))
        fist, curl = False, 0.45
    elif mode == "run":
        near_swing = -52 * math.cos(2*math.pi*p)
        near_elbow = 82
        far_swing = 52 * math.cos(2*math.pi*p)
        far_elbow = 82
        fist, curl = True, 1.0
    else:
        sway = 3.5 * math.sin(t * 0.8)
        near_swing, near_elbow = 6 + sway, 16
        far_swing, far_elbow = -6 - sway, 14
        fist, curl = False, 0.3 + 0.12*math.sin(t*0.8)
    # far arm behind torso edge
    draw_arm(d, (shoulder[0]-0.16*H, shoulder[1]+0.08*H), H,
             far_swing, far_elbow, far=True, fist=fist, curl=curl)
    # near arm
    draw_arm(d, (shoulder[0]+0.10*H, shoulder[1]+0.06*H), H,
             near_swing, near_elbow, far=False, fist=fist, curl=curl)

    # ---- scarf: neck wrap + flowing tail with follow-through lag ----
    neck = (shoulder[0] + 0.10*H, shoulder[1] - 0.16*H)
    wave_ph = (p*2 if mode != "idle" else t*0.5)
    tail_len = (1.55 if mode == "run" else 1.15 if mode == "walk" else 0.85) * H
    pts_top, pts_bot = [], []
    for i in range(9):
        f = i / 8
        x = neck[0] - 0.15*H - tail_len * f
        y = neck[1] + 0.10*H + f*f*(0.55*H if mode != "run" else 0.18*H) \
            + math.sin(wave_ph*math.pi*2 - f*4.2) * 0.10*H * f
        w = (0.17 - 0.05*f) * H
        pts_top.append((x, y - w/2)); pts_bot.append((x, y + w/2))
    d.polygon(pts_top + pts_bot[::-1], fill=SCARF)
    d.line(pts_top, fill=(232,90,96), width=max(2, int(0.02*H)))
    for i in range(1, 8, 2):  # scarf cloth folds
        d.line([pts_top[i], pts_bot[i]], fill=SCARF_SH, width=max(2,int(0.018*H)))
    # fringe
    for k in range(3):
        ex, ey = pts_bot[8][0], pts_top[8][1] + k*0.05*H
        d.line([(ex, ey), (ex-0.12*H, ey+0.06*H)], fill=SCARF_SH,
               width=max(2, int(0.022*H)))
    # neck wrap
    d.polygon([(neck[0]-0.30*H, neck[1]-0.14*H), (neck[0]+0.30*H, neck[1]-0.10*H),
               (neck[0]+0.34*H, neck[1]+0.16*H), (neck[0]-0.26*H, neck[1]+0.20*H)],
              fill=SCARF)
    d.line([(neck[0]-0.28*H, neck[1]+0.02*H), (neck[0]+0.32*H, neck[1]+0.04*H)],
           fill=SCARF_SH, width=max(2, int(0.03*H)))

    # ---- head ----
    nod = math.radians(2.5) if mode == "run" else math.radians(1) * math.sin(t*0.7)
    crown = (shoulder[0] + 0.16*H, shoulder[1] - 1.04*H + breath*0.4)
    draw_head(d, crown, H, nod=nod, blink=blink)
    return {"hip": hip, "shoulder": shoulder, "crown": crown}

# ---------- envelope hand acting ----------
ENV = (232, 222, 196); ENV_SH = (196, 182, 152); ENV_LINE = (150, 134, 104)
def draw_envelope(d, cx, cy, w, ang, bend=0.0):
    """Envelope with flap V, stamp, slight bend (top edge curves)."""
    h = w * 0.62
    def T(x, y):
        # bend: lift middle of top/bottom edges
        y2 = y - bend * h * (1 - (2*x/w)**2) if abs(x) <= w/2 else y
        rx, ry = rot((x, y2), ang)
        return (cx+rx, cy+ry)
    pts = [T(-w/2,-h/2), T(-w/6,-h/2), T(w/6,-h/2), T(w/2,-h/2),
           T(w/2,h/2), T(w/6,h/2), T(-w/6,h/2), T(-w/2,h/2)]
    d.polygon(pts, fill=ENV, outline=ENV_LINE, width=max(2,int(w*0.012)))
    d.line([T(-w/2,-h/2), T(0,h*0.08), T(w/2,-h/2)], fill=ENV_LINE,
           width=max(2,int(w*0.014)), joint="curve")          # flap V
    d.line([T(-w/2,h/2), T(-w*0.08,0), ], fill=ENV_SH, width=max(2,int(w*0.012)))
    d.line([T(w/2,h/2), T(w*0.08,0)], fill=ENV_SH, width=max(2,int(w*0.012)))
    # red wax seal + stamp
    sx, sy = T(0, h*0.08); r = w*0.055
    d.ellipse([sx-r, sy-r, sx+r, sy+r], fill=(168,32,42))
    st = [T(w*0.34,-h*0.42), T(w*0.46,-h*0.42), T(w*0.46,-h*0.20), T(w*0.34,-h*0.20)]
    d.polygon(st, fill=(120,140,180), outline=ENV_LINE, width=2)
    for i in range(3):  # address lines
        d.line([T(-w*0.36, h*0.12+i*h*0.14), T(-w*0.02, h*0.12+i*h*0.14)],
               fill=ENV_LINE, width=max(2,int(w*0.012)))

def grip_fingers(d, ex, ey, w, ang, H, wrap=1.0):
    """Fingers wrapping the envelope front edge + thumb pressure on top.
    wrap 0=open reaching, 1=full grip."""
    # four fingertips curling over the near (bottom) edge
    for i in range(4):
        fx = ex + (i-1.5)*w*0.17
        fy = ey + w*0.30
        seg = 0.115*H*(0.7+0.3*wrap)
        a = math.radians(90) - wrap*math.radians(55)
        p = (fx, fy + (1-wrap)*0.10*H)
        for j in range(2):
            q = (p[0]+math.cos(a)*seg*(1-0.25*j), p[1]-math.sin(a)*seg*(1-0.25*j)*0.4 - seg*0.55)
            capsule(d, p, q, 0.10*H, 0.082*H, SKIN)
            p = q; a -= wrap*math.radians(38)
        nr = 0.028*H
        d.ellipse([p[0]-nr, p[1]-nr*0.7, p[0]+nr, p[1]+nr*0.7], fill=(238,205,185))
    # thumb pressing the front face
    tx, ty = ex - w*0.30, ey + w*0.05
    capsule(d, (tx-0.16*H, ty+0.20*H), (tx, ty), 0.10*H, 0.085*H, SKIN)
    capsule(d, (tx, ty), (tx+0.10*H, ty-0.07*H), 0.085*H, 0.07*H, SKIN)
    # pressure shadow under thumb
    d.ellipse([tx-0.02*H, ty-0.10*H, tx+0.14*H, ty+0.02*H], fill=ENV_SH)

def wrist_of(shoulder, H, swing_deg, elbow_deg):
    a1 = math.radians(90 - swing_deg)
    elbow = (shoulder[0] + UPPER*H*math.cos(a1), shoulder[1] + UPPER*H*math.sin(a1))
    a2 = math.radians(90 - swing_deg - elbow_deg)
    return (elbow[0] + FORE*H*math.cos(a2), elbow[1] + FORE*H*math.sin(a2))

# ---------- background ----------
def draw_bg(d, W, Hh, t=0.0, scroll=0.0):
    for i in range(48):
        f = i / 47
        col = (int(lerp(8, 26, f)), int(lerp(10, 30, f)), int(lerp(26, 54, f)))
        d.rectangle([0, Hh*f, W, Hh*(f+1/47)+1], fill=col)
    # moon
    d.ellipse([W*0.76, Hh*0.05, W*0.76+90, Hh*0.05+90], fill=(238,232,205))
    d.ellipse([W*0.76+34, Hh*0.05-8, W*0.76+118, Hh*0.05+82], fill=(12,16,34))
    # skyline layers
    import random
    for layer, (base, col, seed) in enumerate([
            (0.80, (16,22,44), 7), (0.845, (11,15,32), 13)]):
        rnd = random.Random(seed)
        x = -((scroll*(0.4+layer*0.7)) % 260)
        while x < W + 260:
            bw = rnd.uniform(120, 260)
            bh = rnd.uniform(0.22, 0.52) * Hh
            top = Hh*base - bh
            d.rectangle([x, top, x+bw, Hh*base], fill=col)
            # deco step
            d.rectangle([x+bw*0.3, top-26, x+bw*0.7, top], fill=col)
            for wy in range(int(top)+30, int(Hh*base)-40, 54):
                for wx in range(int(x)+16, int(x+bw)-24, 40):
                    if rnd.random() < 0.34:
                        c = (251,191,36) if rnd.random() < 0.8 else (103,232,249)
                        d.rectangle([wx, wy, wx+15, wy+22], fill=c)
            x += bw + rnd.uniform(8, 40)
    # neon signs
    d.text((W*0.06, Hh*0.30), "HOTE" if int(t*2)%7==3 else "HOTEL", font=font(54), fill=NEON_A)
    if int(t*2)%5 in (1,2):
        d.text((W*0.58, Hh*0.55), "delete(girl);", font=font(34), fill=(120,255,170))
    d.text((W*0.80, Hh*0.38), "BAR", font=font(48), fill=NEON_R)
    d.text((W*0.07, Hh*0.47), "JAZZ", font=font(42), fill=NEON_C)
    # ground + wet reflection sheen
    gy = Hh * 0.845
    d.rectangle([0, gy, W, Hh], fill=(9,11,22))
    d.line([(0, gy), (W, gy)], fill=(70,84,120), width=3)
    for i, (fx, c) in enumerate([(0.12, NEON_A), (0.85, NEON_R), (0.14, NEON_C)]):
        for k in range(7):
            yy = gy + 26 + k*30
            ww = 130 - k*13
            d.line([(W*fx-ww/2, yy), (W*fx+ww/2, yy)],
                   fill=tuple(int(v*0.35) for v in c), width=7)
    # rain
    rnd = random.Random(int(t*12))
    for _ in range(130):
        x, y = rnd.uniform(0, W), rnd.uniform(0, Hh*0.9)
        d.line([(x, y), (x-7, y+34)], fill=(120,150,200), width=2)

# ---------- front view (sheet) ----------
def draw_front(d, cx, ground_y, H):
    hip_y = ground_y - 3.57*H
    sh_y = hip_y - TORSO*H
    # legs + shoes front
    for sgn, far in [(-1, True), (1, False)]:
        hip = (cx + sgn*0.24*H, hip_y)
        knee = (cx + sgn*0.30*H, ground_y - 1.92*H)
        ankle = (cx + sgn*0.32*H, ground_y - ANKLE_H*H)
        col = TROUSER_FAR if far else TROUSER
        capsule(d, hip, knee, 0.44*H, 0.28*H, col)
        capsule(d, knee, ankle, 0.27*H, 0.16*H, col)
        # shoe front: trapezoid widening to toe
        d.polygon([(ankle[0]-0.17*H, ankle[1]-0.06*H), (ankle[0]+0.17*H, ankle[1]-0.06*H),
                   (ankle[0]+0.24*H, ground_y-0.02*H), (ankle[0]-0.24*H, ground_y-0.02*H)],
                  fill=SHOE_FAR if far else SHOE)
        d.rectangle([ankle[0]-0.25*H, ground_y-0.07*H, ankle[0]+0.25*H, ground_y],
                    fill=SOLE)
    # coat front
    hem_y = hip_y + 1.05*H
    d.polygon([(cx-0.78*H, sh_y), (cx+0.78*H, sh_y), (cx+0.62*H, hip_y),
               (cx+0.72*H, hem_y), (cx-0.72*H, hem_y), (cx-0.62*H, hip_y)], fill=COAT)
    d.polygon([(cx-0.30*H, sh_y+0.05*H), (cx+0.30*H, sh_y+0.05*H),
               (cx+0.16*H, hip_y-0.2*H), (cx-0.16*H, hip_y-0.2*H)], fill=SHIRT)
    d.polygon([(cx-0.09*H, sh_y+0.12*H), (cx+0.09*H, sh_y+0.12*H),
               (cx+0.06*H, hip_y-0.45*H), (cx-0.06*H, hip_y-0.45*H)], fill=TIE)
    d.line([(cx-0.30*H, sh_y+0.05*H), (cx-0.16*H, hip_y-0.2*H)], fill=COAT_LIT, width=4)
    d.line([(cx+0.30*H, sh_y+0.05*H), (cx+0.16*H, hip_y-0.2*H)], fill=COAT_LIT, width=4)
    # arms + hands front (fingertips mid-thigh)
    for sgn in (-1, 1):
        sh = (cx + sgn*0.72*H, sh_y + 0.10*H)
        el = (cx + sgn*0.92*H, sh_y + 1.18*H)
        wr = (cx + sgn*0.86*H, sh_y + 2.22*H)
        capsule(d, sh, el, 0.36*H, 0.25*H, COAT)
        capsule(d, el, wr, 0.24*H, 0.17*H, COAT)
        draw_hand(d, wr, math.radians(90 - sgn*6), H, curl=0.3, flip=sgn)
    # scarf wrap
    d.polygon([(cx-0.42*H, sh_y-0.22*H), (cx+0.42*H, sh_y-0.22*H),
               (cx+0.36*H, sh_y+0.14*H), (cx-0.36*H, sh_y+0.14*H)], fill=SCARF)
    # head front: thirds, five-eye width
    crown_y = sh_y - 1.18*H
    hw = 0.36*H
    d.polygon([(cx-hw, crown_y+0.30*H), (cx-hw*0.92, crown_y+0.72*H),
               (cx-hw*0.55, crown_y+0.98*H), (cx, crown_y+1.04*H),
               (cx+hw*0.55, crown_y+0.98*H), (cx+hw*0.92, crown_y+0.72*H),
               (cx+hw, crown_y+0.30*H), (cx+hw*0.7, crown_y+0.05*H),
               (cx-hw*0.7, crown_y+0.05*H)], fill=SKIN)
    for sgn in (-1, 1):  # ears brow->nose band
        ex = cx + sgn*hw
        d.ellipse([ex-0.07*H, crown_y+0.42*H, ex+0.07*H, crown_y+0.70*H],
                  fill=SKIN, outline=SKIN_SH, width=3)
        # brow + eye
        d.line([(cx+sgn*0.07*H, crown_y+0.42*H), (cx+sgn*0.27*H, crown_y+0.40*H)],
               fill=HAIR, width=max(3,int(0.04*H)))
        ec = (cx + sgn*0.17*H, crown_y + 0.51*H)
        d.ellipse([ec[0]-0.075*H, ec[1]-0.038*H, ec[0]+0.075*H, ec[1]+0.038*H],
                  fill=(240,238,232))
        d.ellipse([ec[0]-0.032*H, ec[1]-0.032*H, ec[0]+0.032*H, ec[1]+0.032*H],
                  fill=(40,30,24))
    # nose + lips
    d.line([(cx, crown_y+0.52*H), (cx-0.02*H, crown_y+0.68*H)], fill=SKIN_SH, width=4)
    d.arc([cx-0.09*H, crown_y+0.62*H, cx+0.09*H, crown_y+0.74*H],
          start=20, end=160, fill=SKIN_SH, width=4)
    d.line([(cx-0.13*H, crown_y+0.845*H), (cx+0.13*H, crown_y+0.845*H)],
           fill=(120,70,58), width=max(3,int(0.028*H)))
    d.arc([cx-0.10*H, crown_y+0.82*H, cx+0.10*H, crown_y+0.92*H],
          start=25, end=155, fill=(150,92,76), width=4)
    # hair + fedora front
    d.polygon([(cx-hw, crown_y+0.34*H), (cx-hw*0.85, crown_y+0.08*H),
               (cx+hw*0.85, crown_y+0.08*H), (cx+hw, crown_y+0.34*H),
               (cx+hw*0.6, crown_y+0.24*H), (cx-hw*0.6, crown_y+0.24*H)], fill=HAIR)
    d.polygon([(cx-0.40*H, crown_y+0.30*H), (cx-0.34*H, crown_y-0.06*H),
               (cx+0.34*H, crown_y-0.06*H), (cx+0.40*H, crown_y+0.30*H)], fill=HAT)
    d.rectangle([cx-0.395*H, crown_y+0.19*H, cx+0.395*H, crown_y+0.30*H], fill=HAT_BAND)
    d.ellipse([cx-0.80*H, crown_y+0.24*H, cx+0.80*H, crown_y+0.42*H], fill=HAT)

# ---------- sheet ----------
def make_sheet(path):
    W, Hh = 1800, 2420
    img = Image.new("RGB", (W, Hh), (13, 17, 34))
    d = ImageDraw.Draw(img)
    d.text((60, 44), "XSX STUDIO DETECTIVE — RIG V2", font=font(56), fill=(240,238,232))
    d.text((60, 118), "7.5 heads · Loomis face · palm-wedge hand · heel/arch/toe shoe",
           font=font(30, False), fill=(160,170,200))
    # profile full
    draw_detective(d, 430, 1330, 148, mode="idle", t=0.6)
    d.text((300, 1370), "PROFILE", font=font(34), fill=RIM)
    # front full
    draw_front(d, 1080, 1330, 148)
    d.text((990, 1370), "FRONT", font=font(34), fill=RIM)
    # head closeup
    draw_head(d, (1520, 300), 300, blink=0.0)
    d.text((1400, 660), "FACE PROFILE", font=font(34), fill=RIM)
    # hand detail: relaxed + fist
    draw_hand(d, (1400, 800), math.radians(78), 300, curl=0.35)
    d.text((1330, 1080), "HAND", font=font(34), fill=RIM)
    draw_hand(d, (1630, 800), math.radians(78), 300, fist=True)
    d.text((1560, 1080), "FIST", font=font(34), fill=RIM)
    # shoe detail: flat / heel strike / toe-off
    for i, (pitch, label) in enumerate([(-20, "HEEL STRIKE"), (0, "FLAT"), (42, "TOE-OFF")]):
        ax = 1420 + i*0  # stacked vertically instead
        ay = 1200 + i*128
        draw_shoe(d, (1400, ay), math.radians(pitch), 165)
        d.text((1580, ay-16), label, font=font(28), fill=(200,208,230))
    d.line([(1280, 1180), (1740, 1180)], fill=(60,70,100), width=3)
    # walk cycle strip: contact down passing up
    d.line([(60, 1640), (1740, 1640)], fill=(60,70,100), width=3)
    d.text((60, 1670), "WALK — CONTACT / DOWN / PASSING / UP  (Williams)",
           font=font(36), fill=(240,238,232))
    for i, (ph, label) in enumerate([(0.0,"CONTACT"),(0.16,"DOWN"),
                                     (0.42,"PASSING"),(0.62,"UP")]):
        cx = 260 + i*430
        draw_detective(d, cx, 2300, 72, mode="walk", phase=ph)
        d.text((cx-80, 2330), label, font=font(32), fill=RIM)
    img.save(path)
    print("sheet", path, img.size)

# ---------- video ----------
def frame(t):
    W, Hh = 1080, 1920
    SS = 1.5
    img = Image.new("RGB", (int(W*SS), int(Hh*SS)), (10, 13, 28))
    d = ImageDraw.Draw(img)
    def S(v): return v*SS
    if t < 2.0:
        draw_bg(d, img.width, img.height, t, 0)
        blink = 1.0 if 1.0 < t < 1.17 else 0.0
        draw_detective(d, S(520), S(1622), S(168), mode="idle", t=t, blink=blink)
        label = "IDLE — BREATHING"
    elif t < 5.5:
        lt = t - 2.0
        draw_bg(d, img.width, img.height, t, scroll=lt*330)
        draw_detective(d, S(500), S(1622), S(168), mode="walk", phase=lt/1.05, t=t)
        label = "WALK — CONTACT · DOWN · PASSING · UP"
    elif t < 10.5:
        # ENVELOPE CLOSEUP: reach -> grip -> lift -> pocket -> withdraw
        lt = t - 5.5
        draw_bg(d, img.width, img.height, t, scroll=1155)
        # arm keyframes (swing, elbow, curl)
        arm_keys = [(0.0, 26, 18, 0.15), (0.20, 30, 26, 0.2),
                    (0.32, 29, 40, 0.85), (0.55, 14, 74, 0.9),
                    (0.76, -4, 58, 0.9), (0.88, -12, 36, 0.35),
                    (1.0, 2, 22, 0.25)]
        f = lt / 5.0
        swing, elbow, curl = key_interp(arm_keys, min(f, 0.999))
        info = draw_detective(d, S(310), S(2200), S(275), mode="idle", t=t,
                              arm_override=(swing, elbow, False, curl))
        hip, shoulder = info["hip"], info["shoulder"]
        H = S(275)
        wrist = wrist_of((shoulder[0]+0.10*H, shoulder[1]+0.06*H), H, swing, elbow)
        # envelope path: ledge -> hand -> pocket
        pocket = (hip[0] + 0.30*H, hip[1] + 0.42*H)
        ledge = (S(730), S(1040))
        if f < 0.20:
            ex, ey, eang, bend, wrap = ledge[0], ledge[1], math.radians(-6), 0.0, f/0.20*0.4
        elif f < 0.32:
            g = (f-0.20)/0.12
            ex, ey = ledge; eang = math.radians(-6+4*g); bend = 0.35*g; wrap = 0.4+0.6*g
        elif f < 0.76:
            g = (f-0.32)/0.44; g = g*g*(3-2*g)
            hx, hy = wrist[0]+0.30*H, wrist[1]+0.34*H
            ex = lerp(ledge[0], hx, min(1.0, g*1.6)) if g < 0.62 else lerp(hx, pocket[0]+0.14*H, (g-0.62)/0.38)
            ey = (lerp(ledge[1], hy, min(1.0, g*1.6)) if g < 0.62 else lerp(hy, pocket[1]-0.24*H, (g-0.62)/0.38)) - math.sin(g*math.pi)*0.10*H
            eang = math.radians(lerp(-2, 72, g)); bend = 0.35*(1-g*0.6); wrap = 1.0
        elif f < 0.88:
            g = (f-0.76)/0.12
            ex = pocket[0]+0.18*H - g*0.10*H
            ey = pocket[1]-0.28*H + g*0.52*H
            eang = math.radians(72+10*g); bend = 0.18; wrap = 1.0-0.5*g
        else:
            ex = ey = -9999; eang = 0; bend = 0; wrap = 0
        # pocket flap reacts: lifts as envelope arrives, settles with bounce
        flap = 0.0
        if 0.68 < f < 0.88: flap = math.sin((f-0.68)/0.20*math.pi)
        elif f >= 0.88: flap = 0.25*math.sin((f-0.88)/0.12*math.pi*2)*(1-(f-0.88)/0.12)
        if ex > -9000:
            draw_envelope(d, ex, ey, 0.82*H, eang, bend=bend)
            if f >= 0.76:  # coat front swallows inserted part
                d.polygon([(pocket[0]-0.26*H, pocket[1]+0.02*H),
                           (pocket[0]+0.34*H, pocket[1]-0.04*H),
                           (pocket[0]+0.36*H, pocket[1]+0.50*H),
                           (pocket[0]-0.24*H, pocket[1]+0.52*H)], fill=COAT)
            grip_fingers(d, ex, ey, 0.82*H, eang, H, wrap=wrap)
        # pocket + flap on top
        bulge = 0.06*H if f > 0.85 else 0.0
        d.polygon([(pocket[0]-0.24*H, pocket[1]), (pocket[0]+0.32*H, pocket[1]-0.03*H),
                   (pocket[0]+0.35*H+bulge, pocket[1]+0.44*H),
                   (pocket[0]-0.21*H, pocket[1]+0.47*H)], fill=(26,35,60))
        lift = flap*0.20*H
        d.polygon([(pocket[0]-0.26*H, pocket[1]-0.14*H-lift),
                   (pocket[0]+0.34*H, pocket[1]-0.17*H-lift),
                   (pocket[0]+0.32*H, pocket[1]+0.02*H-lift*0.4),
                   (pocket[0]-0.24*H, pocket[1]+0.04*H-lift*0.4)], fill=(34,45,76))
        d.line([(pocket[0]-0.24*H, pocket[1]+0.44*H), (pocket[0]+0.34*H, pocket[1]+0.41*H)],
               fill=(70,84,124), width=max(2,int(S(3))))
        label = "HAND ACTING — ENVELOPE TO POCKET"
    elif t < 13.5:
        lt = t - 10.5
        phase = lt / 0.62
        draw_bg(d, img.width, img.height, t, scroll=1155 + lt*720)
        info = draw_detective(d, S(500), S(1622), S(168), mode="run", phase=phase, t=t)
        # gripping the letter while running
        H = S(168); shoulder = info["shoulder"]
        swing = -52 * math.cos(2*math.pi*phase)
        wrist = wrist_of((shoulder[0]+0.10*H, shoulder[1]+0.06*H), H, swing, 82)
        ex, ey = wrist[0]+0.30*H, wrist[1]+0.22*H
        draw_envelope(d, ex, ey, 0.85*H, math.radians(-14+8*math.sin(2*math.pi*phase)),
                      bend=0.25)
        grip_fingers(d, ex, ey, 0.85*H, 0, H, wrap=1.0)
        label = "RUN — GRIPPING THE LETTER"
    else:
        lt = t - 13.5
        draw_bg(d, img.width, img.height, t, scroll=3315)
        blink = 1.0 if 0.9 < lt < 1.07 else 0.0
        curl = 0.25 + 0.45*(0.5+0.5*math.sin(lt*2.2))
        draw_detective(d, S(360), S(2280), S(310), mode="idle", t=t, blink=blink,
                       arm_override=(24, 108, False, curl))
        label = "FACE · HAND CLOSEUP"
    # rain splashes + puddle ripples
    import random as _r
    rnd = _r.Random(int(t*10))
    gy = S(1622)
    for _ in range(26):
        x = rnd.uniform(0, img.width); y = gy + rnd.uniform(4, S(120))
        r = rnd.uniform(S(8), S(30))
        d.arc([x-r, y-r*0.32, x+r, y+r*0.32], start=0, end=360,
              fill=(110,140,190), width=max(1,int(S(2))))
        for k in range(3):
            dx = rnd.uniform(-r*0.5, r*0.5)
            d.line([(x+dx, y), (x+dx*1.6, y-rnd.uniform(S(6),S(20)))],
                   fill=(150,180,220), width=max(1,int(S(2))))
    d.text((S(48), S(64)), "DETECTIVE RIG TEST", font=font(S(40)), fill=(240,238,232))
    d.text((S(48), S(118)), label, font=font(S(30)), fill=RIM)
    img = img.resize((W, Hh), Image.LANCZOS)
    # signature glitch slices (2-3 frames every ~2.3s)
    if (t % 2.3) < 0.09:
        rnd = _r.Random(int(t*30))
        for _ in range(5):
            y0 = rnd.randint(80, Hh-160); hh = rnd.randint(8, 42)
            shift = rnd.randint(-46, 46)
            strip = img.crop((0, y0, W, y0+hh))
            img.paste(strip, (shift, y0))
            d2 = ImageDraw.Draw(img)
            d2.line([(0, y0), (W, y0)], fill=(120,255,170), width=2)
    return img

def make_video(path):
    tmp = "/tmp/rig_frames"
    os.makedirs(tmp, exist_ok=True)
    fps, dur = 30, 16.0
    for i in range(int(fps*dur)):
        frame(i/fps).save(f"{tmp}/f{i:04d}.png")
        if i % 60 == 0: print("frame", i)
    subprocess.run(["ffmpeg", "-y", "-framerate", str(fps), "-i", f"{tmp}/f%04d.png",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-profile:v", "high",
                    "-b:v", "12M", "-movflags", "+faststart", path],
                   check=True, capture_output=True)
    print("video", path)

if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    cmd = sys.argv[1] if len(sys.argv) > 1 else "sheet"
    if cmd == "sheet":
        make_sheet(os.path.join(here, "detective-character-sheet.png"))
    elif cmd == "frames":
        os.makedirs("/tmp/rig_qc", exist_ok=True)
        for name, t in [("idle",1.0),("walk_contact",2.0),("walk_down",2.17),
                        ("walk_pass",2.44),("walk_up",2.65),
                        ("env_reach",6.3),("env_grip",7.0),("env_lift",8.2),
                        ("env_pocket",9.6),("env_withdraw",10.2),
                        ("run",11.6),("closeup",14.6)]:
            frame(t).save(f"/tmp/rig_qc/{name}.png")
        print("qc frames done")
    elif cmd == "video":
        make_video(os.path.join(here, "detective-rig-test.mp4"))
