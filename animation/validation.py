"""Motion / stop-motion / lighting validation (pure python).

Automated checks only; visual review is separate and never implied.
"""
import math


def frame_jumps(positions, max_step):
    """Indices where consecutive positions jump more than max_step."""
    bad = []
    for i in range(1, len(positions)):
        d = math.dist(positions[i - 1], positions[i])
        if d > max_step:
            bad.append((i, d))
    return bad


def foot_slide(foot_positions, planted, max_slide=0.01):
    """Planted frames where the foot moved: slide defects."""
    bad = []
    for i in range(1, len(foot_positions)):
        if planted[i] and planted[i - 1]:
            d = math.dist(foot_positions[i - 1], foot_positions[i])
            if d > max_slide:
                bad.append((i, d))
    return bad


def ground_penetration(ys, ground=0.0, tol=0.001):
    return [(i, y) for i, y in enumerate(ys) if y < ground - tol]


def loop_continuity(first, last, tol=1e-6):
    return math.dist(first, last) <= tol


def held_frame_consistency(frames, hold=2):
    """Stop-motion on twos: frames in each hold group must be identical."""
    bad = []
    for g in range(0, len(frames) - hold + 1, hold):
        if any(frames[g + k] != frames[g] for k in range(1, hold)):
            bad.append(g)
    return bad


def brightness_pops(values, max_delta=0.25):
    return [(i, values[i] - values[i - 1])
            for i in range(1, len(values))
            if abs(values[i] - values[i - 1]) > max_delta]


def validate_motion(positions, max_step=0.5):
    jumps = frame_jumps(positions, max_step)
    return {"ok": not jumps, "jumps": jumps, "frames": len(positions)}
