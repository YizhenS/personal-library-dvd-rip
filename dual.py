"""Subtitles with Chinese on top and the English below it."""
import re

from sentences import plain

# One style with sizes set in each line, so the two languages always stay together.
HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, \
StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},68,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,3,1,2,60,60,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
CHINESE_SIZE, ENGLISH_SIZE = 68, 42
ENGLISH_LINE = 80  # characters that fit across the screen at that size


def spaced(chinese):
    """Chinese on one line, with spaces for commas and full stops."""
    text = re.sub(r"[，。、；\n]+|,(?!\d)|(?<![.\d])\.(?![.\d])|(?<!\.)\.$", " ", chinese)
    text = re.sub(r"\s+(?=[”’」》）？！…])", "", text)
    return re.sub(r"\s+", " ", text).strip()


def one_line(english):
    """English on one line, or two balanced ones if it would not fit."""
    words = plain(english).split()
    text = " ".join(words)
    if len(text) <= ENGLISH_LINE:
        return text
    cuts = [(abs(len(" ".join(words[:n])) - len(" ".join(words[n:]))), n) for n in range(1, len(words))]
    n = min(cuts)[1]
    return " ".join(words[:n]) + "\n" + " ".join(words[n:])


def pair(english, chinese):
    """Join two lists of (start, end, text) that share their times."""
    if [c[:2] for c in english] != [c[:2] for c in chinese]:
        raise ValueError("the two languages have different times")
    return [(start, end, spaced(zh), one_line(en)) for (start, end, en), (_, _, zh) in zip(english, chinese)]


def ass(pairs, font="PingFang SC"):
    """The version with two text sizes."""
    def stamp(t):
        cs = round(t * 100)
        return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"

    def safe(text):  # braces and backslashes are commands in this format
        return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", r"\N")

    return HEADER.replace("{font}", font) + "".join(
        f"Dialogue: 0,{stamp(start)},{stamp(end)},Default,,0,0,0,,"
        rf"{{\fs{CHINESE_SIZE}}}{safe(zh)}\N{{\fs{ENGLISH_SIZE}}}{safe(en)}" "\n" for start, end, zh, en in pairs)
