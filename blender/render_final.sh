#!/bin/bash
set -e
cd "$(dirname "$0")"
BL=~/workspace/.tools/blender/blender
$BL -b --python build_noir_shot.py -- still > output/render-still.log 2>&1
echo STILL_OK
# animation: frames 25-96 (72f, 2.4s @30fps) as PNG sequence for post bloom
mkdir -p output/frames
$BL -b output/xsx-noir-blender-proof.blend --python-expr "import bpy; s=bpy.context.scene; s.frame_start=25; s.frame_end=96; s.render.resolution_x=450; s.render.resolution_y=800; s.cycles.samples=16; s.cycles.adaptive_threshold=0.06; s.render.use_persistent_data=True; s.render.image_settings.file_format='PNG'; s.render.filepath='output/frames/f_'" -a > output/render-anim.log 2>&1
echo ANIM_OK
ls output/frames | wc -l
