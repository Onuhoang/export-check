# export-check

Check a finished video before you post it: stray frames, stalls, black gaps, white flashes and silent spots.

```text
$ export-check --report report.html my-video.mp4

== my-video.mp4  8.0s 180x320 30fps 240 frames
     1.80s  STRAY-FRAMES  1 odd frame between two matching pictures (jump 65 in, 65 out)
     2.82s  DEAD-AIR      0.49s gap in audio
     3.97s  HELD-FRAMES   15 identical frames in a row inside moving footage
     6.00s  STRAY-FRAMES  3 odd frames between two matching pictures (jump 122 in, 122 out)
     6.00s  BLACK         black for 0.10s

report: report.html
```

![The HTML report: a timeline of problems, then thumbnails of each flagged frame](docs/report.png)

*A generated test video with faults planted in it.*

## Install

You need Python 3.9+ and [FFmpeg](https://ffmpeg.org) (`ffmpeg` and `ffprobe` on your PATH).

```sh
# FFmpeg: pick your system
winget install ffmpeg          # Windows
brew install ffmpeg            # macOS
sudo apt install ffmpeg        # Debian / Ubuntu

# export-check: from this folder
pip install .
```

## Use

```sh
export-check video.mp4                         # check one video
export-check a.mp4 b.mp4                       # or several
export-check --report report.html video.mp4    # add an HTML page with thumbnails
export-check --json video.mp4                  # machine-readable output
export-check --transcript words.srt video.mp4  # also look for stutters
```

| Option | What it does |
| --- | --- |
| `--allow-holds` | Don't flag held frames. Use for motion graphics and slideshows. |
| `--skip-intro-clip` | Your video opens with another clip, then a deliberate black beat: ignore the beat and everything before it. |
| `--transcript FILE` | Check `.json` or `.srt` word timings for repeated words and false starts. One video at a time. |
| `--json` | Print JSON instead of text. |
| `--report FILE.html` | Write a self-contained HTML report (thumbnails for the first 60 problems per video). |

Exit code: **0** clean, **1** problems found, **2** error (including a missing FFmpeg or an unreadable file).

## What it flags

| Name | Meaning |
| --- | --- |
| `STRAY-FRAMES` | 1 to 4 unrelated frames, then back to the same picture |
| `HELD-FRAMES` | 4 or more identical frames with movement before and after |
| `BLACK` | a black stretch of 0.03 s or longer |
| `FIRST-FRAME` | the video starts on a black frame |
| `FLASH` | a single much brighter frame |
| `SILENT-START`, `DEAD-AIR`, `SILENT-END` | 0.18 s or more below -42 dB |
| `REPEAT`, `REPEAT-PHRASE`, `RESTART` | "the the", "I went I went", "onc- once" (needs `--transcript`) |

Dissolves and ordinary hard cuts are not flagged.

## Stutter checking

export-check does not transcribe. Give it word timings from any speech-to-text tool:

```json
[{"text": "once", "start": 0.40, "end": 0.71}]
```

`{"words": [...]}` and Whisper-style `{"segments": [{"words": [...]}]}` also work, with `word` or `text` as the key.
SRT works best with one word per caption. Longer captions have their time split evenly, so timings are approximate.

Many transcription tools tidy stutters away. If yours does, there is nothing left to find.
The short-word exceptions are English.

## False alarms to expect

A flag means "go and look", not "this is broken".

- **Fade in from black** is reported as `BLACK` and `FIRST-FRAME`.
- **A still title card or deliberate freeze** between moving shots is `HELD-FRAMES`. Try `--allow-holds`.
- **A deliberate flash cut or short insert** of 1 to 4 frames inside one shot is `STRAY-FRAMES`.
- **A solid black or colour block** of 4+ frames is reported twice: once for what it is, once as `HELD-FRAMES`.
- **A natural pause in speech** with no music underneath is `DEAD-AIR`, from about a quarter of a second.
- **Variable frame rate recordings** (screen or phone capture) can show `HELD-FRAMES`, because FFmpeg fills
  timing gaps with copied frames. Times assume a constant frame rate.
- **"that that"** and other correct doubled words are reported as `REPEAT`.

It can also miss things: a stray frame that looks much like its neighbours, or one inside very fast motion.
Long videos use a lot of memory (roughly 1 GB per half hour at 30 fps, or more).

## Tests

The tests generate their own short videos with FFmpeg, so no footage is needed.

```sh
pip install .
cd tests
python -m unittest -v
```

So far they have been run on Windows only. Reports from macOS and Linux are welcome.

## Good first issues

1. Add options for the silence level and shortest gap (currently fixed at -42 dB and 0.18 s).
2. Recognise a fade from black, so it is not reported as a black first frame.
3. Decode frames in chunks, so long videos don't have to fit in memory.
4. Detect variable frame rate and warn about it, or use each frame's real timestamp.
5. Set up automated tests on Windows, macOS and Linux.

## License

[MIT](LICENSE)
