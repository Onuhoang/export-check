"""Builds the short test videos with ffmpeg. No real footage is used."""
import os
import subprocess

FPS = 30
SIZE = "180x320"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TONE = "sine=frequency=440:sample_rate=48000"


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "2", *args], check=True,
                   stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)


def make(path, graph, seconds, audio_filter=None, audio=True):
    """graph is a filter_complex ending in [v]."""
    args = ["-filter_complex", graph]
    if audio:
        sound = f"{TONE}:duration={seconds}" + (f",{audio_filter}" if audio_filter else "")
        args = ["-f", "lavfi", "-i", sound] + args
    args += ["-map", "[v]"] + (["-map", "0:a", "-c:a", "aac"] if audio else [])
    ffmpeg(*args, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
           "-t", str(seconds), path)
    return path


def moving(seconds, source="testsrc2"):
    return f"{source}=size={SIZE}:rate={FPS}:duration={seconds}"


def overlay_frames(color, first, count):
    """Moving footage with `count` solid frames painted over it, starting at frame `first`."""
    return (f"{moving(4)},drawbox=color={color}:t=fill:"
            f"enable='between(n,{first},{first + count - 1})'[v]")


def muted(start, end):
    return f"volume=0:enable='between(t,{start},{end})'"


def build_all(folder):
    """Returns {name: (path, kinds that must be reported)}.

    A solid block of 4 or more frames is also identical frames, hence HELD-FRAMES on some cases.
    """
    def target(name):
        return os.path.join(folder, name + ".mp4")

    cases = {}

    def add(name, expected, graph, seconds=4, **kwargs):
        cases[name] = (make(target(name), graph, seconds, **kwargs), set(expected))

    add("clean_moving", [], f"{moving(4)}[v]")
    add("clean_hard_cuts", [],
        f"{moving(1.5)}[a];{moving(1.5, 'smptebars')}[b];{moving(1.5, 'rgbtestsrc')}[c];"
        "[a][b][c]concat=n=3:v=1:a=0[v]", seconds=4.5)
    add("clean_dissolve", [],
        f"{moving(2.5)},format=yuv420p,settb=AVTB[a];{moving(2.5, 'smptebars')},format=yuv420p,settb=AVTB[b];"
        "[a][b]xfade=transition=fade:duration=1:offset=1.5[v]")
    add("stray_1_frame", ["STRAY-FRAMES"], overlay_frames("red", 45, 1))
    add("stray_4_frames", ["STRAY-FRAMES", "HELD-FRAMES"], overlay_frames("red", 45, 4))
    add("white_flash", ["STRAY-FRAMES", "FLASH"], overlay_frames("white", 45, 1))
    add("black_gap", ["BLACK", "HELD-FRAMES"], overlay_frames("black", 45, 12))
    add("black_first_frame", ["BLACK", "FIRST-FRAME"], overlay_frames("black", 0, 3))
    add("freeze", ["HELD-FRAMES"],
        f"{moving(4)},loop=loop=11:size=1:start=45,setpts=N/{FPS}/TB[v]")
    add("dead_air", ["DEAD-AIR"], f"{moving(4)}[v]", audio_filter=muted(1.5, 2.3))
    add("silent_start", ["SILENT-START"], f"{moving(4)}[v]", audio_filter=muted(0, 0.7))
    add("silent_end", ["SILENT-END"], f"{moving(4)}[v]", audio_filter=muted(3.2, 5))
    add("no_audio", [], f"{moving(4)}[v]", audio=False)
    add("intro_clip_then_beat", ["BLACK", "HELD-FRAMES"], overlay_frames("black", 45, 8))
    return cases
