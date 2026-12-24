"""The picture and sound checks."""
import re
from dataclasses import dataclass

import numpy as np

from . import media

# Picture differences are average grey-level change per pixel, from 0 to 255.
JUMP_MINIMUM = 9             # a change this big can start or end a stray run
JUMP_VS_MOTION = 4           # ...and it must be this many times the usual motion nearby
MOTION_WINDOW = 31           # frames averaged to measure "usual motion nearby"
SAME_PICTURE_RATIO = 0.35    # how close the pictures either side of a stray run must be
MAX_STRAY_FRAMES = 4
STILL_LIMIT = 0.15           # below this, two frames count as identical
MIN_HELD_STEPS = 3           # 3 identical steps = 4 identical frames
FLASH_BRIGHTER_BY = 60
FLASH_NEIGHBOURS_WITHIN = 25
BLACK_FIRST_FRAME = 8
SILENCE_FILTER = "silencedetect=noise=-42dB:d=0.18"
BLACK_FILTER = "blackdetect=d=0.03:pix_th=0.08"

_NUMBER = r"(-?\d+(?:\.\d+)?(?:e-?\d+)?)"


@dataclass
class Issue:
    kind: str
    time: float          # seconds from the start
    message: str
    length: float = 0.0  # seconds, 0 when it is a single moment


def frame_changes(frames):
    """changes[i] is how different frame i+1 is from frame i."""
    return np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))


def find_stray_frames(frames, changes, fps):
    """A picture, then 1-4 unrelated frames, then the first picture again."""
    if len(changes) == 0:
        return []
    half = MOTION_WINDOW // 2
    average = np.convolve(changes, np.ones(MOTION_WINDOW) / MOTION_WINDOW)[half:half + len(changes)]
    threshold = np.maximum(JUMP_MINIMUM, JUMP_VS_MOTION * np.maximum(average, 1.0))
    issues, count, i = [], len(frames), 0
    while i < count - 2:
        if changes[i] > threshold[i]:
            for run in range(1, MAX_STRAY_FRAMES + 1):
                back = i + run
                if back + 1 >= count:
                    break
                if changes[back] > threshold[back]:
                    difference = np.abs(frames[back + 1] - frames[i]).mean()
                    if difference < SAME_PICTURE_RATIO * min(changes[i], changes[back]):
                        issues.append(Issue(
                            "STRAY-FRAMES", (i + 1) / fps,
                            f"{run} odd frame{'s' if run > 1 else ''} between two matching pictures "
                            f"(jump {changes[i]:.0f} in, {changes[back]:.0f} out)", run / fps))
                        i = back
                        break
        i += 1
    return issues


def find_held_frames(changes, fps):
    """A stall: identical frames with real movement both before and after."""
    issues, i = [], 0
    while i < len(changes):
        if changes[i] < STILL_LIMIT:
            end = i
            while end < len(changes) and changes[end] < STILL_LIMIT:
                end += 1
            run = end - i
            before, after = changes[max(0, i - 10):i], changes[end:end + 10]
            if (run >= MIN_HELD_STEPS and len(before) and len(after)
                    and (before < STILL_LIMIT).sum() <= 3 and (after < STILL_LIMIT).sum() <= 3):
                issues.append(Issue("HELD-FRAMES", i / fps,
                                    f"{run + 1} identical frames in a row inside moving footage",
                                    (run + 1) / fps))
            i = end
        i += 1
    return issues


def find_black(path):
    log = media.filter_log(path, ["-map", "0:v:0", "-vf", BLACK_FILTER])
    found = re.findall(rf"black_start:{_NUMBER} black_end:\S+ black_duration:{_NUMBER}", log)
    return [Issue("BLACK", max(0.0, float(start)), f"black for {float(length):.2f}s", float(length))
            for start, length in found]


def find_flashes(frames, fps):
    brightness = frames.mean(axis=(1, 2))
    issues = []
    for i in range(1, len(frames) - 1):
        before, here, after = brightness[i - 1], brightness[i], brightness[i + 1]
        if here - max(before, after) > FLASH_BRIGHTER_BY and abs(before - after) < FLASH_NEIGHBOURS_WITHIN:
            issues.append(Issue("FLASH", i / fps,
                                f"one frame {here:.0f} bright between {before:.0f} and {after:.0f}",
                                1 / fps))
    return issues


def find_black_first_frame(frames):
    if frames[0].mean() < BLACK_FIRST_FRAME:
        return [Issue("FIRST-FRAME", 0.0, "first frame is black")]
    return []


def parse_silence(log, duration):
    starts = [float(x) for x in re.findall(rf"silence_start: {_NUMBER}", log)]
    ends = re.findall(rf"silence_end: {_NUMBER} \| silence_duration: {_NUMBER}", log)
    issues = []
    for i, start in enumerate(starts):
        length = float(ends[i][1]) if i < len(ends) else duration - start
        start = max(0.0, start)
        if start < 0.05:
            issues.append(Issue("SILENT-START", start, f"no audio for the first {length:.2f}s", length))
        elif start + length > duration - 0.05:
            issues.append(Issue("SILENT-END", start, f"no audio for the last {length:.2f}s", length))
        else:
            issues.append(Issue("DEAD-AIR", start, f"{length:.2f}s gap in audio", length))
    return issues


def find_silence(path, duration):
    log = media.filter_log(path, ["-map", "0:a:0", "-af", SILENCE_FILTER])
    return parse_silence(log, duration)


def ignore_intro_clip(issues, duration):
    """For videos built as: borrowed intro clip, deliberate black beat, your own take.

    The black beat is not reported, and neither is anything inside the intro clip
    (except a black first frame).
    """
    beats = [x.time for x in issues if x.kind == "BLACK" and 0.5 < x.time < duration - 0.5]
    if not beats:
        return issues
    kept = [x for x in issues
            if not (x.kind == "BLACK" and x.time in beats)
            and not (x.kind == "HELD-FRAMES" and any(abs(x.time - b) < 0.25 for b in beats))]
    intro_end = min(beats) + 0.3
    return [x for x in kept if x.kind == "FIRST-FRAME" or x.time >= intro_end]


def check_video(path, allow_holds=False, skip_intro_clip=False, speech_issues=()):
    """Run every check. Returns (info, frame_count, issues sorted by time)."""
    info = media.probe(path)
    frames = media.read_small_frames(path)
    changes = frame_changes(frames)
    issues = find_stray_frames(frames, changes, info.fps)
    if not allow_holds:
        issues += find_held_frames(changes, info.fps)
    issues += find_black(path)
    issues += find_flashes(frames, info.fps)
    issues += find_black_first_frame(frames)
    if info.has_audio:
        issues += find_silence(path, info.duration)
    issues += list(speech_issues)
    if skip_intro_clip:
        issues = ignore_intro_clip(issues, info.duration)
    return info, len(frames), sorted(issues, key=lambda x: x.time)
