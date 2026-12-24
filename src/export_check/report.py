"""A single self-contained HTML page: timeline plus a thumbnail of each problem."""
import base64
import html
import os

from . import media

MAX_PICTURED = 60  # problems per video that get thumbnails

_STYLE = """
:root{color-scheme:light}
body{margin:0;padding:32px;background:#fff;color:#141414;font:17px/1.5 system-ui,Segoe UI,Arial,sans-serif}
main{max-width:1040px;margin:0 auto}
h1{font-size:28px;margin:0 0 24px}
h2{font-size:22px;margin:32px 0 4px;overflow-wrap:anywhere}
.badge{display:inline-block;padding:2px 12px;border-radius:999px;font-weight:700}
.bad{background:#fde3e0;color:#8c1204}.ok{background:#def3e2;color:#0b5a1d}
.line{position:relative;height:40px;background:#eee;border:1px solid #bbb;border-radius:6px;margin:16px 0 4px}
.line a{position:absolute;top:0;bottom:0;min-width:6px;background:#c62d1f;border-radius:2px}
.ends{display:flex;justify-content:space-between;font-size:16px}
.card{border:1px solid #ccc;border-radius:10px;padding:16px;margin-top:16px}
.card:target{border-color:#c62d1f;box-shadow:0 0 0 2px #c62d1f}
.shots{display:flex;gap:12px;flex-wrap:wrap;margin-top:8px}
figure{margin:0;text-align:center;font-size:16px}
img{width:220px;max-width:100%;border:3px solid #ddd;border-radius:6px;display:block}
.flagged img{border-color:#c62d1f}
"""


def clock(seconds):
    minutes, rest = divmod(seconds, 60)
    return f"{int(minutes)}:{rest:05.2f}"


def _shots(issue, info, frame_count):
    """(label, frame number) pictures to show for one problem."""
    def clamp(n):
        return min(max(n, 0), frame_count - 1)
    first = clamp(int(round(issue.time * info.fps)))
    shots = [("flagged", first)]
    if issue.kind in ("STRAY-FRAMES", "FLASH"):
        after = first + max(1, int(round(issue.length * info.fps)))
        if first > 0:
            shots.insert(0, ("before", first - 1))
        if after < frame_count:
            shots.append(("after", after))
    return shots


def _video_section(number, result):
    path, info, frame_count, issues = result
    name = html.escape(os.path.basename(path))
    badge = (f'<span class="badge bad">{len(issues)} problem{"s" if len(issues) != 1 else ""}</span>'
             if issues else '<span class="badge ok">clean</span>')
    parts = [f"<section><h2>{name}</h2><p>{badge} &nbsp; {info.duration:.1f}s, {info.width}x{info.height}, "
             f"{info.fps:g} fps, {frame_count} frames"
             f"{'' if info.has_audio else ', <b>no audio track</b>'}</p>", '<div class="line">']
    total = max(info.duration, 0.001)
    for i, issue in enumerate(issues):
        left = min(99.4, 100 * issue.time / total)
        width = min(100 - left, 100 * issue.length / total)
        parts.append(f'<a href="#p{number}-{i}" style="left:{left:.2f}%;width:{width:.2f}%" '
                     f'title="{clock(issue.time)} {issue.kind}"></a>')
    parts.append(f'</div><div class="ends"><span>{clock(0)}</span><span>{clock(info.duration)}</span></div>')

    shots = [_shots(x, info, frame_count) for x in issues[:MAX_PICTURED]]
    pictures = media.thumbnails(path, [n for group in shots for _, n in group], info.fps)
    for i, issue in enumerate(issues):
        parts.append(f'<div class="card" id="p{number}-{i}"><b>{clock(issue.time)} &middot; {issue.kind}</b><br>'
                     f"{html.escape(issue.message)}")
        if i < len(shots):
            parts.append('<div class="shots">')
            for label, frame in shots[i]:
                if frame in pictures:
                    data = base64.b64encode(pictures[frame]).decode("ascii")
                    parts.append(f'<figure class="{label}"><img alt="{label} frame {frame}" '
                                 f'src="data:image/jpeg;base64,{data}">{label}, frame {frame}</figure>')
            parts.append("</div>")
        parts.append("</div>")
    if len(issues) > MAX_PICTURED:
        parts.append(f"<p>Only the first {MAX_PICTURED} problems have thumbnails.</p>")
    parts.append("</section>")
    return "".join(parts)


def write_report(destination, results):
    """results is a list of (path, info, frame_count, issues)."""
    body = "".join(_video_section(i, result) for i, result in enumerate(results))
    page = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>export-check report</title><style>{_STYLE}</style></head>"
            f"<body><main><h1>export-check report</h1>{body}</main></body></html>")
    with open(destination, "w", encoding="utf-8") as handle:
        handle.write(page)
