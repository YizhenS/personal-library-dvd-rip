"""Tests the subtitle reader on small made-up pictures. Tesseract is not needed."""
import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import subtitles

FONT = {
    "H": ["#..#", "#..#", "####", "#..#", "#..#"],
    "o": ["....", "....", "####", "#..#", "####"],
    "t": [".#..", "####", ".#..", ".#..", ".###"],
    "l": ["#", "#", "#", "#", "#"],
    "I": ["#", "#", "#", "#", "#"],
    "i": ["#", ".", "#", "#", "#"],
    "n": ["....", "....", "####", "#..#", "#..#"],
    "e": ["####", "#..#", "####", "#...", "####"],
}


def picture(text):
    rows = []
    for line in text.split("\n"):
        drawn = [""] * 5
        for char in line:
            for y in range(5):
                drawn[y] += "......" if char == " " else FONT[char][y] + ".."
        rows += drawn + [""] * 6
    width = max(map(len, rows))
    return [bytes(190 if c == "#" else 0 for c in row.ljust(width, ".")) for row in rows]


class SubtitlesTest(unittest.TestCase):
    def read(self, real, seen):
        with mock.patch.object(subtitles, "tesseract", return_value=seen):
            return subtitles.ocr([picture(text) for text in real], None)

    def test_mistakes_are_voted_out(self):
        real = ["Hot tin", "Hot line", "Hot\ntone", "Ho tone", "toe"]
        seen = ["Hot fin", "Hof line", "Hot\ntone", "Ho tone", "toe"]
        self.assertEqual(self.read(real, seen), real)

    def test_i_and_l_drawn_the_same(self):
        seen = Counter({"Ian": 3, "lan": 1, "late": 2})
        for word, want in (("l", "I"), ("l'm", "I'm"), ("l'll", "I'll"), ("we'll", "we'll"), ("lt", "It"),
                           ("lTALlAN", "ITALIAN"), ("lan", "Ian"), ("late", "late"), ("All", "All"),
                           ("''lt", "''It"), ("world", "world")):
            unsure = [n for n, c in enumerate(word) if c == "l"]
            self.assertEqual(subtitles.fix_i(word, unsure, seen), want)

    def test_decode_packet(self):
        # 4x2 picture: the top row is colour 1, the bottom row is colour 2. Forced.
        top, bottom = bytes([0x11, 0x00]), bytes([0x12, 0x00])  # run of 4: value 4<<2|c
        data = top + bottom
        control = 4 + len(data)
        body = (bytes([0, 0]) + control.to_bytes(2, "big") + bytes([0, 3, 0x32, 0x10, 4, 0xFF, 0xF0])
                + bytes([5]) + (0 << 36 | 3 << 24 | 0 << 12 | 1).to_bytes(6, "big")
                + bytes([6, 0, 4, 0, 6, 0xFF]))
        packet = (control + len(body)).to_bytes(2, "big") + control.to_bytes(2, "big") + data + body
        rows, forced = subtitles.decode(packet, [0, 100, 200, 250] + [0] * 12)
        self.assertEqual((rows, forced), ([bytes([100] * 4), bytes([200] * 4)], True))

    def test_srt_drops_empty_lines_and_overlaps(self):
        text = subtitles.srt([(1, 5, "One"), (3, 4, " "), (4.5, 3661.25, "Two")])
        self.assertEqual(text, "1\n00:00:01,000 --> 00:00:04,500\nOne\n\n"
                               "2\n00:00:04,500 --> 01:01:01,250\nTwo\n")


if __name__ == "__main__":
    unittest.main()
