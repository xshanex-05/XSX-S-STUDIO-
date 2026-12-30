# ANIMATION-SYSTEM-ARCHITECTURE

See ANIMATION-ENGINEERING-PLAYBOOK.md for the central reference; this file records the ANIMATION-SYSTEM-ARCHITECTURE slice.

Layers: curves -> clip_engine (tracks/layers) -> character_motion/ik/hand/facial -> cloth/hair physics -> environment/weather/vfx -> lighting profiles -> camera rig -> material families -> Blender scene (leap_*, showcase) -> grade_post -> ffmpeg. Proof scripts (*_proof.py) are history/regression only; production imports the modules above. Deterministic seeds at every layer; simulation baked for random-access render.
