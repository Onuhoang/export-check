"""Everything that talks to ffmpeg and ffprobe."""
import json
import os
import shutil
import subprocess
from dataclasses import dataclass

import numpy as np

# Frames are compared as tiny grey pictures: fast, and blind to compression noise.
SMALL_WIDTH, SMALL_HEIGHT = 72, 128

# Stops console windows popping up on Windows when run from a GUI app.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

INSTALL_HELP = (
    "Install FFmpeg (it includes ffprobe) and make sure both are on your PATH:\n"
    "  Windows:       winget install ffmpeg\n"
    "  macOS:         brew install ffmpeg\n"
    "  Debian/Ubuntu: sudo apt install ffmpeg"
)


class MediaError(Exception):
    """A problem the user can act on: missing tool, unreadable file."""


@dataclass
class VideoInfo:
    duration: float
    fps: float
    width: int
    height: int
    has_audio: bool


def require_ffmpeg():
    missing = [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]
    if missing:
        raise MediaError(f"{' and '.join(missing)} not found.\n{INSTALL_HELP}")


def _run(command, data=None):
    result = subprocess.run(command, input=data, capture_output=True,
                            stdin=None if data is not None else subprocess.DEVNULL,
                            creationflags=_NO_WINDOW)
    if result.returncode != 0:
        lines = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise MediaError(f"{command[0]} failed: {lines[-1] if lines else 'unknown error'}")
    return result


def probe(path):
    if not os.path.isfile(path):
        raise MediaError(f"file not found: {path}")
    out = _run(["ffprobe", "-v", "error", "-show_entries",
                "stream=codec_type,r_frame_rate,width,height:format=duration",
                "-of", "json", os.path.abspath(path)]).stdout
    data = json.loads(out.decode("utf-8", "replace"))
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise MediaError(f"no video stream in {path}")
    try:
        top, bottom = video["r_frame_rate"].split("/")
        fps = float(top) / float(bottom)
        duration = float(data["format"]["duration"])
    except (KeyError, ValueError, ZeroDivisionError):
        raise MediaError(f"could not read the duration or frame rate of {path}")
    return VideoInfo(duration, fps, video.get("width", 0), video.get("height", 0),
                     any(s.get("codec_type") == "audio" for s in streams))


def read_small_frames(path):
    """All frames as an array shaped (count, height, width)."""
    raw = _run(["ffmpeg", "-v", "error", "-i", os.path.abspath(path), "-map", "0:v:0",
                "-vf", f"scale={SMALL_WIDTH}:{SMALL_HEIGHT},format=gray",
                "-f", "rawvideo", "-"]).stdout
    size = SMALL_WIDTH * SMALL_HEIGHT
    count = len(raw) // size
    if count == 0:
        raise MediaError(f"no frames could be decoded from {path}")
    frames = np.frombuffer(raw, np.uint8, count * size)
    return frames.reshape(count, SMALL_HEIGHT, SMALL_WIDTH).astype(np.int16)


def filter_log(path, filter_args):
    """Run an analysis filter and return what ffmpeg printed about it."""
    result = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", os.path.abspath(path)]
                  + filter_args + ["-f", "null", "-"])
    return result.stderr.decode("utf-8", "replace")


def thumbnails(path, frame_numbers, fps, box=320):
    """JPEG bytes for the requested frame numbers, as {frame_number: bytes}."""
    wanted = sorted(set(frame_numbers))
    if not wanted:
        return {}
    # fps= numbers the frames the same way the analysis saw them; setpts= closes the gaps left by
    # select=, which ffmpeg would otherwise fill with copies of the previous picture.
    pick = "+".join(f"eq(n,{n})" for n in wanted)
    raw = _run(["ffmpeg", "-v", "error", "-i", os.path.abspath(path), "-map", "0:v:0", "-vf",
                f"fps={fps},select='{pick}',setpts=N/({fps})/TB,scale={box}:{box}:force_original_aspect_ratio=decrease,"
                f"pad={box}:{box}:(ow-iw)/2:(oh-ih)/2:color=0xe6e6e6,format=rgb24",
                "-f", "rawvideo", "-"]).stdout
    size = box * box * 3
    pictures = {}
    for index, number in enumerate(wanted):
        pixels = raw[index * size:(index + 1) * size]
        if len(pixels) < size:
            break
        pictures[number] = _run(
            ["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{box}x{box}",
             "-i", "-", "-frames:v", "1", "-c:v", "mjpeg", "-q:v", "5", "-f", "image2pipe", "-"],
            data=pixels).stdout
    return pictures
