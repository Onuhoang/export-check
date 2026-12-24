import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import videos
from export_check.detect import check_video, parse_silence
from export_check.media import thumbnails
from export_check.speech import find_stutters, load_transcript

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def cli(*args, env=None):
    return subprocess.run([sys.executable, "-m", "export_check", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env, creationflags=_NO_WINDOW)


class VideoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix="export check é ")  # spaces and accents on purpose
        cls.cases = videos.build_all(cls.folder)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def path(self, name):
        return self.cases[name][0]

    def test_every_case_reports_exactly_what_was_planted(self):
        for name, (path, expected) in self.cases.items():
            with self.subTest(name):
                issues = check_video(path)[2]
                self.assertEqual({x.kind for x in issues}, expected, [(x.kind, x.time) for x in issues])

    def test_times_are_right(self):
        for name, kind, when in [("stray_1_frame", "STRAY-FRAMES", 1.5), ("freeze", "HELD-FRAMES", 1.5),
                                 ("black_gap", "BLACK", 1.5), ("dead_air", "DEAD-AIR", 1.5)]:
            with self.subTest(name):
                issue = next(x for x in check_video(self.path(name))[2] if x.kind == kind)
                self.assertAlmostEqual(issue.time, when, delta=0.08)

    def test_allow_holds(self):
        self.assertEqual(check_video(self.path("freeze"), allow_holds=True)[2], [])

    def test_skip_intro_clip(self):
        self.assertEqual(check_video(self.path("intro_clip_then_beat"), skip_intro_clip=True)[2], [])

    def test_exit_codes(self):
        self.assertEqual(cli(self.path("clean_moving")).returncode, 0)
        self.assertEqual(cli(self.path("black_gap")).returncode, 1)
        self.assertEqual(cli(os.path.join(self.folder, "missing.mp4")).returncode, 2)
        broken = os.path.join(self.folder, "broken.mp4")
        with open(broken, "w") as handle:
            handle.write("not a video")
        self.assertEqual(cli(broken).returncode, 2)
        self.assertEqual(cli(self.path("black_gap"), broken).returncode, 2)

    def test_json(self):
        result = cli("--json", self.path("clean_moving"), self.path("stray_1_frame"))
        data = json.loads(result.stdout)
        self.assertEqual([item["clean"] for item in data], [True, False])
        self.assertEqual(data[1]["issues"][0]["kind"], "STRAY-FRAMES")

    def test_report(self):
        page = os.path.join(self.folder, "report.html")
        result = cli("--report", page, self.path("stray_1_frame"), self.path("clean_moving"))
        self.assertEqual(result.returncode, 1, result.stderr)
        with open(page, encoding="utf-8") as handle:
            text = handle.read()
        self.assertEqual(text.count("data:image/jpeg;base64,"), 3)  # before, flagged, after
        self.assertNotIn(self.folder, text)

    def test_thumbnails_show_the_right_frames(self):
        pictures = thumbnails(self.path("stray_1_frame"), [44, 45, 46, 100], 30.0)
        self.assertEqual(sorted(pictures), [44, 45, 46, 100])
        redness = {n: self.average_colour(jpeg) for n, jpeg in pictures.items()}
        self.assertGreater(redness[45][0] - redness[45][1], 90)  # the planted red frame
        self.assertLess(redness[44][0] - redness[44][1], 60)
        self.assertNotEqual(pictures[46], pictures[100])

    def average_colour(self, jpeg):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-vf", "crop=100:200,scale=1:1,format=rgb24",
                              "-f", "rawvideo", "-"], input=jpeg, capture_output=True, check=True,
                             creationflags=_NO_WINDOW).stdout
        return tuple(raw[:3])

    def test_report_will_not_overwrite_a_video(self):
        path = self.path("clean_moving")
        size = os.path.getsize(path)
        self.assertEqual(cli("--report", path, path).returncode, 2)
        self.assertEqual(os.path.getsize(path), size)

    def test_missing_ffmpeg_is_explained(self):
        env = dict(os.environ, PATH=self.folder)
        result = cli(self.path("clean_moving"), env=env)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Install FFmpeg", result.stderr)

    def test_transcript_from_command_line(self):
        transcript = os.path.join(self.folder, "words.srt")
        with open(transcript, "w", encoding="utf-8") as handle:
            handle.write("1\n00:00:00,500 --> 00:00:01,500\nthe the end\n")
        result = cli("--transcript", transcript, self.path("clean_moving"))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("REPEAT", result.stdout)


class TextTests(unittest.TestCase):
    def words(self, sentence, gap=0.05):
        return [(w, i * (0.3 + gap), i * (0.3 + gap) + 0.3) for i, w in enumerate(sentence.split())]

    def kinds(self, sentence, **kwargs):
        return [x.kind for x in find_stutters(self.words(sentence, **kwargs))]

    def test_stutters(self):
        self.assertEqual(self.kinds("see the the dog"), ["REPEAT"])
        self.assertEqual(self.kinds("onc- once upon"), ["RESTART"])
        self.assertEqual(self.kinds("I went I went home"), ["REPEAT-PHRASE"])
        self.assertEqual(self.kinds("wait th\u2014 what"), ["RESTART"])

    def test_normal_speech_is_quiet(self):
        self.assertEqual(self.kinds("a about to today, we can go"), [])
        self.assertEqual(self.kinds("no no", gap=1.0), [])

    def test_json_shapes(self):
        word = {"text": "hi", "start": 0, "end": 1}
        other = {"word": " hi", "start": 0, "end": 1}
        for data in ([word], {"words": [word]}, {"segments": [{"words": [other]}]}):
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
                json.dump(data, handle)
            self.assertEqual(load_transcript(handle.name), [("hi", 0.0, 1.0)])
            os.remove(handle.name)

    def test_silence_that_starts_just_below_zero(self):
        log = ("silence_start: -0.0013\nsilence_end: 0.5 | silence_duration: 0.5013\n"
               "silence_start: 2\nsilence_end: 2.4 | silence_duration: 0.4\n")
        self.assertEqual([x.kind for x in parse_silence(log, 5)], ["SILENT-START", "DEAD-AIR"])


if __name__ == "__main__":
    unittest.main()
