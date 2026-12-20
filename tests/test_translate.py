"""Tests translation with a stand-in for the language model."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import translate

CUES = [(1, 2, "<i>I asked Liz\nto stay.</i>"), (3, 4, "-Is it Liz?\n-Yes."), (5, 6, "17"), (7, 8, "Go home.")]


class TranslateTest(unittest.TestCase):
    def setUp(self):
        self.prompts, self.saved, self.saves = [], {}, 0

    def run_with(self, answer):
        def ask(prompt, temperature=0.2):
            self.prompts.append(prompt)
            items = re.findall(r"^\[(\d+)\] (.*)$", prompt, re.M)
            return answer(prompt, items)

        def save():
            self.saves += 1

        return translate.translate(CUES, "Simplified Chinese", "Film", ask, self.saved, save)

    @staticmethod
    def good(prompt, items):
        return "\n".join(f"[{n}] 译{text if text[0].isdigit() else '文'}。" for n, text in items)

    def test_speakers_times_and_tags(self):
        cues, left = self.run_with(self.good)
        self.assertEqual(cues, [(1, 2, "译文。"), (3, 4, "-译文。\n-译文。"), (5, 6, "译17。"), (7, 8, "译文。")])
        self.assertEqual(left, [])
        self.assertIn("Liz translates to 译文", self.prompts[-1])
        self.assertGreater(self.saves, 0)

    def test_missing_lines_are_asked_again(self):
        def forgetful(prompt, items):
            return self.good(prompt, items[:-1] if len(items) > 1 else items)
        cues, left = self.run_with(forgetful)
        self.assertEqual((len(cues), left), (4, []))

    def test_line_that_is_never_translated_stays_english_and_is_reported(self):
        def stubborn(prompt, items):
            return "\n".join(f"[{n}] {t if t == 'Go home.' else '译文'}" for n, t in items)
        cues, left = self.run_with(stubborn)
        self.assertEqual((cues[-1][2], left), ("Go home.", ["Go home."]))

    def test_finished_work_is_not_repeated(self):
        first = self.run_with(self.good)
        self.prompts.clear()
        self.assertEqual(self.run_with(self.good), first)
        self.assertEqual(self.prompts, [])

    def test_clean(self):
        self.assertEqual(translate.clean("喂， 上帝 ？我有 DVD 和 10 个"), "喂，上帝？我有DVD和10个")


if __name__ == "__main__":
    unittest.main()
