"""Repeated words and false starts, read from a transcript you supply."""
import json
import re

from .detect import Issue
from .media import MediaError

# Short words that are often the start of the next word on purpose ("a about", "in into").
SHORT_WORDS = {"a", "i", "in", "on", "an", "to", "it", "so", "we", "he", "me", "my", "be", "by", "no",
               "go", "up", "us", "at", "as", "if", "is", "of", "or", "do", "am"}
_SRT_TIME = r"(\d+):(\d\d):(\d\d)[,.](\d{1,3})"


def _words_from_json(data):
    if isinstance(data, dict):
        if "words" in data:
            data = data["words"]
        elif "segments" in data:
            data = [w for segment in data["segments"] for w in segment["words"]]
    if not isinstance(data, list):
        raise ValueError("expected a list of words")
    words = []
    for item in data:
        text = item["text"] if "text" in item else item["word"]
        words.append((str(text).strip(), float(item["start"]), float(item["end"])))
    return words


def _seconds(parts):
    hours, minutes, seconds, millis = parts
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis.ljust(3, "0")) / 1000


def _words_from_srt(text):
    words = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = block.strip().split("\n")
        for index, line in enumerate(lines):
            match = re.match(rf"\s*{_SRT_TIME}\s*-->\s*{_SRT_TIME}", line)
            if not match:
                continue
            start, end = _seconds(match.groups()[:4]), _seconds(match.groups()[4:])
            spoken = re.sub(r"<[^>]*>|\{[^}]*\}", "", " ".join(lines[index + 1:])).split()
            # A caption with several words gets its time shared out evenly (approximate).
            for n, word in enumerate(spoken):
                step = (end - start) / len(spoken)
                words.append((word, start + n * step, start + (n + 1) * step))
            break
    if not words:
        raise ValueError("no captions found")
    return words


def load_transcript(path):
    """Read a .json or .srt transcript as a list of (text, start, end)."""
    try:
        with open(path, encoding="utf-8-sig") as handle:
            content = handle.read()
        if str(path).lower().endswith(".srt"):
            return _words_from_srt(content)
        return _words_from_json(json.loads(content))
    except OSError as error:
        raise MediaError(f"cannot read transcript {path}: {error.strerror}")
    except (ValueError, KeyError, TypeError) as error:
        raise MediaError(f"bad transcript {path}: {error}")


def _plain(text):
    return re.sub(r"[^\w']|_", "", text.lower())


def find_stutters(words):
    spoken = [(_plain(text), start, end, text) for text, start, end in words if _plain(text)]
    issues = []
    for first, second in zip(spoken, spoken[1:]):
        plain, start, end, text = first
        next_plain, next_start, _, next_text = second
        gap = next_start - end
        if plain == next_plain and gap < 0.8:
            issues.append(Issue("REPEAT", start, f'"{text} {next_text}" said twice'))
        elif (len(plain) < len(next_plain) and next_plain.startswith(plain) and gap < 0.6
              and not re.search(r"[,.;:!?]$", text.strip()) and plain not in SHORT_WORDS):
            issues.append(Issue("RESTART", start,
                                f'"{text}" then "{next_text}": a word that was started twice'))
        elif text.endswith(("-", "\u2014")):
            issues.append(Issue("RESTART", start, f'"{text}" cut off mid-word'))
    for a, b, c, d in zip(spoken, spoken[1:], spoken[2:], spoken[3:]):
        if a[0] == c[0] and b[0] == d[0] and a[0] != b[0] and c[1] - b[2] < 0.8:
            issues.append(Issue("REPEAT-PHRASE", a[1], f'"{a[3]} {b[3]}" said twice in a row'))
    return issues
