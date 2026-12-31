"""Encode Lantern Keeper frames + synthesized score, ffprobe verify.
Stop frames are 12fps unique poses duplicated to 24fps (on twos).
Native render 360x640, encoded 720x1280 labelled upscale in report."""
import json, math, os, subprocess, sys
import numpy as np

ROOT = os.path.expanduser("~/workspace/your_files/xsx-studio-part1/lantern-keeper")
SR = 48000

def score(path):
    t = np.arange(SR * 12) / SR; out = np.zeros((len(t), 2))
    rng = np.random.default_rng(7)
    wind = np.convolve(rng.normal(0, 1, len(t)), np.ones(4000) / 4000, 'same') * 0.05
    out[:, 0] += wind; out[:, 1] += np.roll(wind, 900)
    notes = [(0.5, 392), (2.0, 440), (3.5, 523), (5.0, 587), (6.5, 523),
             (8.2, 659), (9.0, 784), (10.0, 880), (11.0, 1047)]
    for st, f in notes:
        i = int(st * SR); n = int(1.6 * SR); tt = np.arange(n) / SR
        env = np.exp(-tt * 2.2) * np.minimum(1, tt * 40)
        tone = (np.sin(2 * np.pi * f * tt) + 0.4 * np.sin(4 * np.pi * f * tt)) * env * 0.16
        m=min(n, len(out)-i); out[i:i+m, 0] += tone[:m]; out[i:i+m, 1] += tone[:m] * 0.9
    for st in np.arange(1.0, 4.2, 0.42):  # footsteps
        i = int(st * SR); n = int(0.09 * SR)
        out[i:i+n] += (rng.normal(0, 1, (n, 2)) * np.exp(-np.arange(n) / (0.02 * SR))[:, None] * 0.05)
    out *= 0.89 / max(1e-6, np.abs(out).max())
    pcm = (out * 32767).astype('<i2')
    subprocess.run(['ffmpeg', '-y', '-f', 's16le', '-ar', str(SR), '-ac', '2',
                    '-i', '-', '-c:a', 'aac', '-b:a', '160k', path],
                   input=pcm.tobytes(), check=True, capture_output=True)

def encode(profile, fps_in):
    frames = os.path.join(ROOT, f'frames-{profile}', 'f%04d.png')
    out = os.path.join(ROOT, f'lantern-keeper-{profile}.mp4')
    subprocess.run(['ffmpeg', '-y', '-framerate', str(fps_in), '-i', frames,
                    '-i', os.path.join(ROOT, 'score.m4a'),
                    '-vf', 'scale=720:1280:flags=lanczos,fps=24,format=yuv420p',
                    '-c:v', 'libx264', '-crf', '18', '-preset', 'medium',
                    '-c:a', 'aac', '-shortest', '-movflags', '+faststart', out],
                   check=True, capture_output=True)
    probe = subprocess.run(['ffprobe', '-v', 'quiet', '-print_format', 'json',
                            '-show_streams', '-show_format', '-count_frames', out],
                           capture_output=True, text=True, check=True).stdout
    open(os.path.join(ROOT, f'ffprobe-{profile}.json'), 'w').write(probe)
    d = json.loads(probe); v = [s for s in d['streams'] if s['codec_type'] == 'video'][0]
    print(profile, v['width'], v['height'], v.get('nb_read_frames'), d['format']['duration'])
    return out

if __name__ == '__main__':
    score(os.path.join(ROOT, 'score.m4a'))
    encode('stop', 12); encode('smooth', 24)
