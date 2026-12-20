import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import dual


class DualTest(unittest.TestCase):
    def test_chinese_uses_spaces_for_commas(self):
        self.assertEqual(dual.spaced("所以，你还是辩解说，\n一位神秘的陌生人。"), "所以 你还是辩解说 一位神秘的陌生人")
        self.assertEqual(dual.spaced("喂，上帝？“我是粉丝。”"), "喂 上帝？“我是粉丝”")
        self.assertEqual(dual.spaced("10.5公里……"), "10.5公里……")
        self.assertEqual(dual.spaced("17."), "17")
        self.assertEqual(dual.spaced("等等..."), "等等...")
        self.assertEqual(dual.spaced("-谢谢。\n-不客气。"), "-谢谢 -不客气")

    def test_english_is_one_line_unless_too_long(self):
        self.assertEqual(dual.one_line("<i>So, again,\nyour alibi</i>"), "So, again, your alibi")
        self.assertEqual(len(dual.one_line("word " * 17).split("\n")), 2)

    def test_files(self):
        pairs = dual.pair([(1, 2.5, "Hi {you}")], [(1, 2.5, "你好。")])
        self.assertTrue(dual.ass(pairs).endswith(
            "Dialogue: 0,0:00:01.00,0:00:02.50,Default,,0,0,0,,{\\fs68}你好\\N{\\fs42}Hi (you)\n"))
        with self.assertRaises(ValueError):
            dual.pair([(1, 2, "a")], [(1, 3, "b")])


if __name__ == "__main__":
    unittest.main()
