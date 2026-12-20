import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sentences import plain, regroup


class SentencesTest(unittest.TestCase):
    def texts(self, cues, *others):
        return [c[2] for c in regroup(cues, others)]

    def test_joins_a_sentence_and_takes_punctuation_from_the_other_track(self):
        cues = [(1, 3, "You, me..."), (3.2, 5, "...macadamia nuts.")]
        self.assertEqual(self.texts(cues), ["You, me macadamia nuts."])
        other = [(1, 3, "You, me,"), (3.2, 5, "macadamia nuts.")]
        self.assertEqual(regroup(cues, [other]), [(1, 5, "You, me, macadamia nuts.")])

    def test_complete_subtitles_do_not_change(self):
        cues = [(1, 2, "Oh, no. I changed\njobs."), (2.1, 3, "<i>Good.</i>"), (3.1, 4, "She just wasn't gonna...."),
                (4.1, 5, "Really?")]
        self.assertEqual(regroup(cues), cues)

    def test_speakers_pauses_and_sounds_stay_apart(self):
        for second in ((3.2, 5, "-...was Tara's friend.\n-Brian."), (9, 10, "...was late."), (3.2, 5, "[SIGHS]"),
                       (3.2, 5, "LIZ: Hello.")):
            cues = [(1, 3, "The one who" if second[2][0] in "[L" else "The one who..."), second]
            self.assertEqual(regroup(cues), cues)

    def test_limits_order_and_words(self):
        cues = [(n * 3, n * 3 + 2.8, f"{'...' if n else ''}<i>then we walked along the river\nand looked at "
                                     f"boats{'.' if n == 9 else '...'}</i>") for n in range(10)]
        result = regroup(cues)
        for start, end, text in result:
            lines = plain(text).split("\n")
            self.assertLessEqual(len(lines), 2)
            self.assertLessEqual(max(map(len, lines)), 42)
            self.assertTrue(0 < end - start <= 7.01)
            self.assertEqual((text[:3], text[-4:]), ("<i>", "</i>"))
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(result, result[1:])))
        words = " ".join(plain(c[2]) for c in result).split()
        self.assertEqual(words, ("then we walked along the river and looked at boats " * 10).strip().split()[:-1] + ["boats."])


if __name__ == "__main__":
    unittest.main()
