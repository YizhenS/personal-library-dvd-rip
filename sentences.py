"""Regroup subtitles so each one shows a sentence, or a natural part of a long one.

DVDs often cut a sentence over several subtitles: "a friend..." "...who was asked".
Those are joined and cut again with the usual streaming limits. Subtitles that
already end with their sentence are left exactly as they are.
"""
import re
from bisect import bisect_right
from dataclasses import dataclass
from difflib import SequenceMatcher

LINE = 42  # characters
LONGEST, SHORTEST = 7.0, 1.0  # seconds
PAUSE = 1.0  # a longer silence always starts a new subtitle
GAP = 0.08  # between two subtitles made from one
SENTENCE_END = re.compile(r"""(?<!\.)[.!?]["')\]]*$|\.{3,}["')\]]*$|--["']*$|[\])♪]$""")
# Words that usually start a new part of a sentence, so a cut before them reads well.
OPENERS = set("""and but or nor so yet because if when while where who which that than as until unless
    although though since before after with without for from in on at to by of into about like""".split())
# Words that belong with what follows, so a cut after them reads badly.
STICKY = OPENERS | set("a an the my your his her its our their".split())
LEANING = STICKY | set("""this these those i you he she we they
    is are was were be been am not no very really more can could will would should have has had
    do does did don't didn't i'm you're he's she's it's we're they're i've to""".split())


@dataclass
class Word:
    text: str
    italic: bool
    start: float = 0.0
    end: float = 0.0
    cue: int = 0


def plain(text):
    return re.sub(r"</?i>", "", text)


def key(text):
    return re.sub(r"[^\w']", "", text).lower()


def words_of(cue, number=0):
    """The words of one (start, end, text), timed by their position in the text."""
    start, end, text = cue
    words, italic = [], False
    for part in re.split(r"(</?i>)", text):
        if part in ("<i>", "</i>"):
            italic = part == "<i>"
        else:
            words += [Word(w, italic, cue=number) for w in part.split()]
    total = sum(len(w.text) + 1 for w in words) or 1
    done = 0
    for w in words:
        w.start = start + (end - start) * done / total
        done += len(w.text) + 1
        w.end = start + (end - start) * done / total
    return words


def several_speakers(text):
    return any(line.startswith("-") and not line.startswith("--") for line in plain(text).split("\n"))


def continues(first, second):
    """Whether the second subtitle carries on the sentence of the first."""
    a, b = plain(first[2]), plain(second[2])
    if second[0] - first[1] > PAUSE or several_speakers(a) or several_speakers(b):
        return False
    if re.match(r"[\[(♪]|[A-Z][A-Z0-9 .'&]+:", b) or (a.isupper() != b.isupper() and len(b) > 2):
        return False
    if re.search(r"(?<!\.)\.\.\.$", a):
        return b.startswith("...")
    return bool(re.search(r"[\w,;']$", a)) and not b.startswith("...")


class Reference:
    """Other subtitles of the same speech. They supply punctuation and exact times."""

    def __init__(self, tracks, cues):
        self.words = [w for n, cue in enumerate(cues) for w in words_of(cue, n)]
        self.same = {}  # position in self.words -> [(words of another track, position there)]
        mine = [key(w.text) for w in self.words]
        for track in tracks:
            theirs = [w for n, cue in enumerate(track) for w in words_of(cue, n)]
            matcher = SequenceMatcher(None, mine, [key(w.text) for w in theirs], False)
            for a, b, size in matcher.get_matching_blocks():
                for n in range(size):
                    if size > 1 and abs(self.words[a + n].start - theirs[b + n].start) < 5:
                        self.same.setdefault(a + n, []).append((theirs, b + n))
        self.first = {}  # cue number -> position of its first word
        for n, w in enumerate(self.words):
            self.first.setdefault(w.cue, n)

    def punctuation(self, n):
        """What follows word n where another track does not cut there, or None."""
        for theirs, m in self.same.get(n, []):
            mark = re.search(r"[^\w']*$", theirs[m].text)[0]
            if re.fullmatch(r"""[,;:.!?]?["']*""", mark):
                return mark
        return None

    def improve_times(self, words, offset):
        """Where another track starts a subtitle, its time beats our estimate."""
        anchors = []
        for n, w in enumerate(words):
            if n == 0 or words[n - 1].cue != w.cue:
                anchors.append((n, w.start))
                continue
            for theirs, m in self.same.get(offset + n, []):
                if m and theirs[m - 1].cue != theirs[m].cue and abs(theirs[m].start - w.start) < 1.5:
                    anchors.append((n, theirs[m].start))
                    break
        anchors.append((len(words), words[-1].end))
        anchors = [a for n, a in enumerate(anchors) if n == 0 or a[1] > anchors[n - 1][1]]
        for (a, t0), (b, t1) in zip(anchors, anchors[1:]):
            # Stretch only inside one cue. Its neighbours keep their own silence.
            group = [w for w in words[a:b] if w.cue == words[a].cue]
            if len(group) < b - a:
                t1 = group[-1].end
            total, done = sum(len(w.text) + 1 for w in group), 0
            for w in group:
                w.start = t0 + (t1 - t0) * done / total
                done += len(w.text) + 1
                w.end = t0 + (t1 - t0) * done / total


def cut_cost(left, right):
    """How badly a cut between two words reads. 0 is the end of a sentence."""
    if SENTENCE_END.search(left.text):
        return 0
    if re.search(r"""[,;:]["']*$""", left.text):
        return 4
    opener = key(right.text) in OPENERS
    cost = 9 if opener else 16
    if key(left.text) in (STICKY if opener else LEANING):
        cost += 12
    if left.text[:1].isupper() and right.text[:1].isupper():
        cost += 10  # probably a name
    return cost


def lay_out(words):
    """Break words into at most two lines, or return None if they do not fit."""
    texts = [w.text for w in words]
    whole = " ".join(texts)
    if len(whole) <= LINE:
        return [words]
    if len(whole) > 2 * LINE + 1:
        return None
    best = None
    for n in range(1, len(words)):
        a, b = len(" ".join(texts[:n])), len(" ".join(texts[n:]))
        if max(a, b) <= LINE:
            cost = cut_cost(words[n - 1], words[n]) + abs(a - b) * 0.5 + (2 if a > b else 0)
            if best is None or cost < best[0]:
                best = cost, n
    return best and [words[:best[1]], words[best[1]:]]


def divide(words):
    """Choose the cuts with the lowest total cost. Returns lists of words."""
    best = [(0.0, 0)] + [(float("inf"), 0)] * len(words)
    for end in range(1, len(words) + 1):
        for start in range(end - 1, -1, -1):
            group = words[start:end]
            if len(" ".join(w.text for w in group)) > 2 * LINE + 1:
                break
            if lay_out(group) is None:
                continue
            seconds = group[-1].end - group[0].start
            if seconds > LONGEST and len({w.cue for w in group}) > 1:
                continue
            cost = best[start][0] + 1
            if end < len(words):
                cost += cut_cost(words[end - 1], words[end])
                if words[end].cue == words[end - 1].cue:
                    cost += 1  # its time is an estimate
            cost += 20 * max(0, SHORTEST - seconds)
            cost += max(0, len(" ".join(w.text for w in group)) / max(seconds, 0.1) - 20)  # too fast to read
            # Prefer not to show a sentence together with a piece of another one.
            inner = [n for n in range(1, len(group)) if cut_cost(group[n - 1], group[n]) == 0]
            if inner:
                cost += 2
                if start and cut_cost(words[start - 1], words[start]):
                    cost += 5
                if not SENTENCE_END.search(group[-1].text):
                    cost += 5
            if cost < best[end][0]:
                best[end] = cost, start
    if best[-1][0] == float("inf"):
        return None
    groups, end = [], len(words)
    while end:
        start = best[end][1]
        groups.insert(0, words[start:end])
        end = start
    return groups


def render(words):
    lines = []
    for line in lay_out(words):
        text = " ".join(f"<i>{w.text}</i>" if w.italic else w.text for w in line)
        lines.append(text.replace("</i> <i>", " "))
    return "\n".join(lines).replace("</i>\n<i>", "\n")


def regroup(cues, others=()):
    """Return (start, end, text) cues cut by sentence. others: tracks of the same speech."""
    cues = [c for c in cues if plain(c[2]).strip()]
    crowded = [c for track in (cues, *others) for c in track if several_speakers(c[2])]
    crowded.sort()
    starts = [c[0] for c in crowded]

    def shared(cue):  # another track shows that two people speak here
        n = bisect_right(starts, (cue[0] + cue[1]) / 2) - 1
        return n >= 0 and crowded[n][1] > (cue[0] + cue[1]) / 2

    reference = Reference(others, cues)
    result, n = [], 0
    while n < len(cues):
        last = n
        while (last + 1 < len(cues) and continues(cues[last], cues[last + 1])
               and not shared(cues[last]) and not shared(cues[last + 1])):
            last += 1
        groups = None
        if last > n:
            offset = reference.first[n]
            size = sum(len(words_of(c)) for c in cues[n:last + 1])
            words = [Word(w.text, w.italic, w.start, w.end, w.cue)
                     for w in reference.words[offset:offset + size]]
            reference.improve_times(words, offset)
            for i in range(1, size):  # remove the dots that marked the cut
                if words[i].cue != words[i - 1].cue and words[i - 1].text.endswith("..."):
                    mark = reference.punctuation(offset + i - 1)
                    words[i - 1].text = words[i - 1].text[:-3] + (mark or "")
                    words[i].text = words[i].text[3:]
            words = [w for w in words if w.text]
            groups = divide(words)
        if groups:
            made = [[g[0].start, g[-1].end, render(g)] for g in groups]
            for a, b in zip(made, made[1:]):
                a[1] = min(a[1], b[0] - GAP)
            result += map(tuple, made)
        else:
            result += cues[n:last + 1]
        n = last + 1
    return result
