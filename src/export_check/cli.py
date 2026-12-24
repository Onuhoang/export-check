"""Command line entry point."""
import argparse
import json
import os
import sys

from . import __version__, media
from .detect import check_video
from .report import write_report
from .speech import find_stutters, load_transcript

EXIT_CLEAN, EXIT_PROBLEMS, EXIT_ERROR = 0, 1, 2


def build_parser():
    parser = argparse.ArgumentParser(
        prog="export-check",
        description="Check finished videos for stray frames, held frames, black gaps, a black first "
                    "frame, white flashes and audio dead air.",
        epilog="Exit code: 0 = clean, 1 = problems found, 2 = error.")
    parser.add_argument("videos", nargs="+", metavar="VIDEO")
    parser.add_argument("--allow-holds", action="store_true",
                        help="do not flag held frames (for motion graphics and slideshows)")
    parser.add_argument("--skip-intro-clip", action="store_true",
                        help="for videos that open with another clip, then a deliberate black beat: "
                             "ignore the beat and everything before it")
    parser.add_argument("--transcript", metavar="FILE",
                        help="word timings (.json or .srt) to check for repeated words and false starts; "
                             "one video only")
    parser.add_argument("--json", action="store_true", help="print the results as JSON")
    parser.add_argument("--report", metavar="FILE.html", help="also write an HTML report")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _print_video(path, info, frame_count, issues):
    print(f"\n== {os.path.basename(path)}  {info.duration:.1f}s {info.width}x{info.height} "
          f"{info.fps:g}fps {frame_count} frames")
    if not info.has_audio:
        print("   note: no audio track, so the audio checks were skipped")
    if not issues:
        print("   clean")
    for issue in issues:
        print(f"   {issue.time:6.2f}s  {issue.kind:13} {issue.message}")


def run(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.transcript and len(args.videos) > 1:
        parser.error("--transcript works with one video at a time")
    if args.report and not args.report.lower().endswith((".html", ".htm")):
        parser.error("--report needs a file name ending in .html")

    media.require_ffmpeg()
    speech = find_stutters(load_transcript(args.transcript)) if args.transcript else []

    results, output, failed = [], [], False
    for path in args.videos:
        try:
            info, frame_count, issues = check_video(path, args.allow_holds, args.skip_intro_clip, speech)
        except media.MediaError as error:
            print(f"export-check: {error}", file=sys.stderr)
            output.append({"file": path, "error": str(error)})
            failed = True
            continue
        results.append((path, info, frame_count, issues))
        output.append({
            "file": path, "duration": round(info.duration, 3), "fps": round(info.fps, 3),
            "width": info.width, "height": info.height, "frames": frame_count,
            "has_audio": info.has_audio, "clean": not issues,
            "issues": [{"kind": x.kind, "time": round(x.time, 2), "length": round(x.length, 2),
                        "message": x.message} for x in issues]})
        if not args.json:
            _print_video(path, info, frame_count, issues)

    if args.json:
        print(json.dumps(output, indent=1))
    if args.report and results:
        write_report(args.report, results)
        print(f"\nreport: {args.report}", file=sys.stderr if args.json else sys.stdout)

    if failed:
        return EXIT_ERROR
    return EXIT_PROBLEMS if any(issues for *_, issues in results) else EXIT_CLEAN


def main():
    for stream in (sys.stdout, sys.stderr):  # odd file names must not crash old consoles
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    try:
        code = run()
    except KeyboardInterrupt:
        code = EXIT_ERROR
    except (media.MediaError, OSError) as error:
        print(f"export-check: {error}", file=sys.stderr)
        code = EXIT_ERROR
    except Exception as error:  # a crash must never look like "problems found"
        print(f"export-check: unexpected error: {type(error).__name__}: {error}", file=sys.stderr)
        code = EXIT_ERROR
    sys.exit(code)
