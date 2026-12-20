"""Turn DVD subtitles, which are low-resolution pictures, into text subtitles.

Tesseract reads every picture, then its mistakes are voted out: a DVD draws a
given letter with the same pixels every time, so each distinct shape gets the
character Tesseract read most often for it across the whole film.
"""
import json
import os
import re
import subprocess
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

from sentences import regroup

UNKNOWN = "\0"
MARGIN = 20
TITLES = ("English", "English (SDH)", "English (foreign dialogue only)")
VERSION = "2"  # raise this when the text improves, so `dvdrip subs` redoes older files
SLANT = 0.2  # how far italics lean, in pixels across per pixel up


class SubtitleError(Exception):
    pass


# --- Reading the pictures -------------------------------------------------

def unhex(dump):
    """Bytes from ffprobe's hex dump, whose lines look like '00000000: 2320 566f  # V'."""
    return bytes.fromhex("".join(line[10:50] for line in dump.splitlines()).replace(" ", ""))


def decode(packet, palette):
    """Decode one DVD subtitle packet into (rows of brightness, forced)."""
    def word(i):
        return packet[i] << 8 | packet[i + 1]

    def nibbles(i):
        a, b = packet[i], packet[i + 1]
        return b & 15, b >> 4, a & 15, a >> 4

    forced, colours, alphas, box, offsets = False, None, None, None, None
    position, following = None, word(2)
    while position != following:  # the last control block points to itself
        position, i = following, following + 4
        following = word(position + 2)
        while packet[i] != 0xFF:
            command, i = packet[i], i + 1
            if command == 0:
                forced = True
            elif command == 3:
                colours, i = colours or nibbles(i), i + 2
            elif command == 4:
                alphas, i = alphas or nibbles(i), i + 2  # later ones are fades
            elif command == 5:
                value = int.from_bytes(packet[i:i + 6], "big")
                box, i = box or [value >> shift & 0xFFF for shift in (36, 24, 12, 0)], i + 6
            elif command == 6:
                offsets, i = offsets or (word(i), word(i + 2)), i + 4
            elif command == 7:
                i += word(i)
            elif command > 2:
                raise ValueError(f"unknown subtitle command {command}")
    width, height = box[1] - box[0] + 1, box[3] - box[2] + 1
    shades = [bytes([palette[c] * a // 15]) for c, a in zip(colours, alphas)]
    rows = [b""] * height
    for field in (0, 1):  # even lines are stored first, then odd lines
        at = offsets[field] * 2
        for y in range(field, height, 2):
            row = bytearray()
            while len(row) < width:
                value = 0
                for limit in (4, 16, 64, 0):
                    value = value << 4 | (packet[at >> 1] >> (0 if at & 1 else 4) & 15)
                    at += 1
                    if value >= limit:
                        break
                row += shades[value & 3] * (value >> 2 or width)
            rows[y] = bytes(row[:width])
            at += at & 1
    return rows, forced


def read_track(path, index):
    """Return a list of (start, end, rows, forced) for one subtitle stream."""
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", str(index), "-show_data", "-of", "json",
         "-show_entries", "stream=extradata:packet=pts_time,duration_time,data", str(path)],
        capture_output=True, text=True)
    try:
        info = json.loads(result.stdout)
        header = unhex(info["streams"][0]["extradata"]).decode("latin-1")
        palette = [max(bytes.fromhex(c)) for c in re.search(r"palette: *(.*)", header)[1].split(", ")]
        cues = []
        for p in info["packets"]:
            rows, forced = decode(unhex(p["data"]), palette)
            start = float(p["pts_time"])
            cues.append((start, start + float(p.get("duration_time", 3)), rows, forced))
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise SubtitleError(f"could not read subtitle track {index}: {error!r} {result.stderr.strip()}")
    return cues


# --- Splitting pictures into letters --------------------------------------

def blobs(rows):
    """Connected groups of bright pixels, each a list of (y, first x, last x)."""
    limit = max(map(max, rows)) * 0.9
    table = bytes(49 if v and v >= limit else 32 for v in range(256))
    groups, above = [], []
    for y, row in enumerate(rows):
        current = []
        for match in re.finditer(rb"1+", row.translate(table)):
            x0, x1 = match.start(), match.end() - 1
            touching = []
            for a0, a1, group in above:
                while "into" in group:
                    group = group["into"]
                if a0 <= x1 + 1 and a1 >= x0 - 1 and group not in touching:
                    touching.append(group)
            home = touching[0] if touching else {"runs": []}
            if not touching:
                groups.append(home)
            for other in touching[1:]:
                home["runs"] += other.pop("runs")
                other["into"] = home
            home["runs"].append((y, x0, x1))
            current.append((x0, x1, home))
        above = current
    return [sorted(g["runs"]) for g in groups if "runs" in g]


def sharpness(runs, slant):
    """How upright the strokes are once the given slant is removed."""
    columns = Counter()
    for y, x0, x1 in runs:
        shift = round(y * slant)
        columns[x0 + shift] += 1
        columns[x1 + 1 + shift] -= 1
    return sum(n * n for n in columns.values())


def covers(a0, a1, b0, b1):
    """Whether two ranges overlap by at least half of the shorter one."""
    return min(a1, b1) - max(a0, b0) + 1 >= 0.5 * (min(a1 - a0, b1 - b0) + 1)


def letters(rows):
    """Split a picture into lines, each (letter shapes, gap before each, looks italic)."""
    parts = sorted(blobs(rows), key=lambda runs: runs[0][0])
    lines = []
    for runs in parts:
        top, bottom = runs[0][0], runs[-1][0]
        if lines and top <= lines[-1][1] + 4:  # 4 pixels bridges the gap in "?" and "i"
            lines[-1][0].append(runs)
            lines[-1][1] = max(lines[-1][1], bottom)
        else:
            lines.append([[runs], bottom])
    result = []
    for parts, _ in lines:
        every = [run for runs in parts for run in runs]
        italic = sharpness(every, SLANT) > sharpness(every, 0)
        slant = SLANT if italic else 0
        glyphs = []  # [left, right, top, bottom, runs, upright left and right]; left and right without slant
        for runs in parts:
            left = min(x0 + y * slant for y, x0, _ in runs)
            right = max(x1 + y * slant for y, _, x1 in runs)
            top, bottom = runs[0][0], runs[-1][0]
            x0, x1 = min(r[1] for r in runs), max(r[2] for r in runs)
            for g in glyphs:  # join dots and accents to their letters
                apart = top > g[3] or bottom < g[2]
                # An upright colon can sit in an italic line, so either way of measuring will do.
                if apart and (covers(left, right, g[0], g[1]) or covers(x0, x1, g[5], g[6])):
                    g[:] = (min(left, g[0]), max(right, g[1]), min(top, g[2]), max(bottom, g[3]),
                            g[4] + runs, min(x0, g[5]), max(x1, g[6]))
                    break
            else:
                glyphs.append([left, right, top, bottom, list(runs), x0, x1])
        glyphs.sort(key=lambda g: g[0])
        shapes = []
        for g in glyphs:
            y0, x0 = min(r[0] for r in g[4]), min(r[1] for r in g[4])
            shapes.append(tuple(sorted((y - y0, a - x0, b - x0) for y, a, b in g[4])))
        edges = [glyphs[0][0], *(g[1] for g in glyphs[:-1])]
        result.append((shapes, [g[0] - edge for g, edge in zip(glyphs, edges)], italic))
    return result


# --- Reading and correcting the text --------------------------------------

def tesseract(pictures, work, language):
    """Return the raw text Tesseract sees in each picture."""
    files = []
    for n, rows in enumerate(pictures):
        top = max(map(max, rows)) or 1
        dark = bytes(255 - min(v, top) * 255 // top for v in range(256))  # black text on white
        width = len(rows[0]) + 2 * MARGIN
        side, edge = b"\xff" * MARGIN, b"\xff" * (width * MARGIN)
        path = Path(work, f"{n:05}.pgm")
        path.write_bytes(b"P5 %d %d 255\n" % (width, len(rows) + 2 * MARGIN) + edge
                         + b"".join(side + r.translate(dark) + side for r in rows) + edge)
        files.append(str(path))
    jobs = min(os.cpu_count() or 1, len(files))

    def read(job):
        mine = files[job::jobs]
        listing = Path(work, f"list{job}")
        listing.write_text("\n".join(mine))
        try:
            result = subprocess.run(
                ["tesseract", str(listing), "-", "-l", language, "--psm", "6", "--dpi", "100"],
                capture_output=True, text=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        except FileNotFoundError:
            raise SubtitleError("tesseract is not installed. Run scripts/install-tools.sh.")
        pages = result.stdout.split("\f")
        if len(pages) == len(mine) + 1 and not pages[-1].strip():
            pages.pop()  # some versions also end the last page with a separator
        if result.returncode or len(pages) != len(mine):
            raise SubtitleError(f"tesseract failed: {result.stderr.strip()[-300:]}")
        return pages

    texts = [""] * len(files)
    with ThreadPoolExecutor(jobs) as pool:
        for job, pages in enumerate(pool.map(read, range(jobs))):
            texts[job::jobs] = pages
    return texts


def tidy(text):
    """Plain punctuation, one character per shape: a double quote is two marks."""
    for old, new in (("|", "I"), ("“", '"'), ("”", '"'), ("‘", "'"), ("’", "'"),
                     ("—", "--"), ("…", "..."), ('"', "''")):
        text = text.replace(old, new)
    return text


def learn(lines):
    """Vote on the character for every shape. lines: (shapes, gaps, italic, OCR text).

    Returns {shape: text} and the shapes that stand for both I and l."""
    seen = Counter(s for shapes, *_ in lines for s in shapes)
    votes = defaultdict(Counter)
    for shapes, _, _, text in lines:
        text = text.replace(" ", "")
        if len(shapes) == len(text):
            for shape, char in zip(shapes, text):
                votes[shape][char] += 1

    def winners(share):
        return {s: v.most_common(1)[0][0] for s, v in votes.items()
                if v.most_common(1)[0][1] > 0.5 * v.total() and v.total() >= share * seen[s]}

    # Touching letters form one shape, so their lines rarely have matching lengths.
    # Leave those out here, then read them from what is left between known letters.
    both = {s for s, v in votes.items() if min(v["I"], v["l"]) > 0.05 * v.total()}
    known = {**winners(0.4), **{s: "l" for s in both}}
    votes.clear()
    for shapes, _, _, text in lines:
        guess, text = "".join(known.get(s, UNKNOWN) for s in shapes), text.replace(" ", "")
        for kind, a0, a1, b0, b1 in SequenceMatcher(None, guess, text, False).get_opcodes():
            if kind == "replace" and guess[a0:a1] == UNKNOWN and b1 - b0 <= 3:
                votes[shapes[a0]][text[b0:b1]] += 1
    known.update(winners(0))
    # Tesseract has no music notes. They are what is left standing alone or in brackets.
    places = defaultdict(list)
    for shapes, *_ in lines:
        alone = all(known.get(s, "[") in "[]()" for s in shapes)
        for s in shapes:
            if s not in known:
                places[s].append(alone)
    known.update({s: "♪" for s, alone in places.items() if len(alone) > 2 and all(alone)})
    return known, both


def spacing(lines):
    """Learn to tell spaces from gaps between letters, using the OCR text as a guide.

    Letters such as j, f and 1 have their own margins, so a gap is modelled as
    margin after the left letter + margin before the right letter + maybe a space.
    Returns a function (left shape, right shape, gap) -> whether it is a space."""
    samples = []
    for shapes, gaps, _, text in lines:
        if len(gaps) == len(text.replace(" ", "")):
            first = [n == 0 for word in text.split() for n in range(len(word))]
            samples += zip(shapes, shapes[1:], gaps[1:], first[1:])
    after, before, space, base = {}, {}, 0, 0

    def mean(values, pull=0):  # pull keeps rarely seen letters close to average
        return sum(values) / (len(values) + pull) if values else 0

    for _ in range(8):
        rest = [(a, b, gap - after.get(a, 0) - before.get(b, 0), new) for a, b, gap, new in samples]
        base = mean([r for _, _, r, new in rest if not new])
        space = mean([r for _, _, r, new in rest if new]) - base
        for margins, other, side in ((after, before, 0), (before, after, 1)):
            found = defaultdict(list)
            for sample in samples:
                left = sample[2] - base - space * sample[3] - other.get(sample[1 - side], 0)
                found[sample[side]].append(left)
            margins.update({s: mean(v, 2) for s, v in found.items()})
    return lambda a, b, gap: gap - after.get(a, 0) - before.get(b, 0) - base > space / 2


def fix_i(word, unsure, seen):
    """Choose between I and l at the unsure positions, which are drawn the same."""
    chars = list(word)
    sure = [c for n, c in enumerate(chars) if c.isalpha() and n not in unsure]
    shouting = len(sure) > 1 and all(c.isupper() for c in sure)
    for n in unsure:
        starts = n == 0 or not chars[n - 1].isalpha()
        after = word[n + 1:n + 2]
        if shouting:
            chars[n] = "I"
        elif starts and not (n > 1 and chars[n - 1] == "'" and chars[n - 2].isalpha()):  # not we'll
            if after.lower() in tuple("aeiouy"):
                tail = re.match(r"\w*", word[n + 1:])[0]
                chars[n] = "I" if seen["I" + tail] > seen["l" + tail] else "l"
            else:
                chars[n] = "I"
        else:
            chars[n] = "l"
    return "".join(chars)


def ocr(pictures, work, language="eng"):
    """Return the text of each picture, with <i> tags around italics."""
    texts = [[" ".join(tidy(line).split()) for line in page.splitlines() if line.strip()]
             for page in tesseract(pictures, work, language)]
    split = [letters(rows) for rows in pictures]
    lines = [(*line, text) for a, b in zip(split, texts) if len(a) == len(b)
             for line, text in zip(a, b)]
    known, both = learn(lines)
    is_space = spacing(lines)
    seen = Counter(w for page in texts for line in page for w in re.findall(r"\w+", line))
    leaning = defaultdict(list)
    for shapes, _, italic, _ in lines:
        for s in shapes:
            leaning[s].append(italic)
    leaning = {s: sum(v) / len(v) for s, v in leaning.items()}

    result = []
    for picture, text in zip(split, texts):
        if not all(s in known for shapes, *_ in picture for s in shapes):
            result.append("\n".join(text).replace("''", '"'))  # keep what Tesseract read
            continue
        out = []
        for shapes, gaps, _ in picture:
            words = [[shapes[0]]]
            for left, shape, gap in zip(shapes, shapes[1:], gaps[1:]):
                if is_space(left, shape, gap):
                    words.append([])
                words[-1].append(shape)
            line = []
            for word in words:
                text, unsure = "", []
                for s in word:
                    if s in both:
                        unsure.append(len(text))
                    text += known[s]
                text = fix_i(text, unsure, seen).replace("''", '"')
                slanted = sum(leaning.get(s, 0) for s in word) > 0.5 * len(word)
                line.append(f"<i>{text}</i>" if slanted else text)
            out.append(" ".join(line).replace("</i> <i>", " "))
        result.append("\n".join(out).replace("</i>\n<i>", "\n"))
    return result


def srt(cues):
    """SubRip text for a list of (start, end, text)."""
    def stamp(t):
        ms = round(t * 1000)
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"

    cues = [c for c in cues if c[2].strip()]
    blocks = []
    for n, (start, end, text) in enumerate(cues):
        if n + 1 < len(cues):
            end = min(end, max(cues[n + 1][0], start + 0.001))
        blocks.append(f"{n + 1}\n{stamp(start)} --> {stamp(end)}\n{text}\n")
    return "\n".join(blocks)


# --- Putting the text into the video file ---------------------------------

def stream_hashes(path, streams):
    maps = [arg for n in streams for arg in ("-map", f"0:{n}")]
    result = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), *maps, "-c", "copy",
                             "-f", "streamhash", "-hash", "md5", "-"], capture_output=True, text=True)
    if result.returncode:
        raise SubtitleError(f"ffmpeg could not read {path}: {result.stderr.strip()[-300:]}")
    return [line.split(",", 1)[1] for line in result.stdout.splitlines()]


def tag(stream, name):
    return {k.lower(): v for k, v in stream.get("tags", {}).items()}.get(name)


def text_tracks(path, pictures, work):
    """OCR the English tracks. Returns a list of (srt file, title, disposition)."""
    read, tracks, forced, written = [], [], [], set()
    for stream in pictures:
        if stream.get("tags", {}).get("language") != "eng":
            continue
        cues = read_track(path, stream["index"])
        if not cues:
            continue
        folder = Path(work, f"track{stream['index']}")
        folder.mkdir()
        texts = ocr([rows for _, _, rows, _ in cues], folder)
        read.append((folder, cues, [(a, b, text) for (a, b, _, _), text in zip(cues, texts)]))
    for folder, cues, timed in read:
        others = [track for *_, track in read if track is not timed]
        texts = [text for *_, text in timed]
        sounds = sum("[" in text for text in texts) > 0.01 * len(texts)
        must_show = [cue for cue, (*_, flag) in zip(timed, cues) if flag]
        versions = [(tracks, timed, *(("English (SDH)", "hearing_impaired") if sounds else ("English", "0")))]
        if must_show and len(must_show) < len(cues):
            versions.append((forced, must_show, "English (foreign dialogue only)", "forced"))
        for group, version, title, disposition in versions:
            text = srt(regroup(version, others))
            if text in written:
                continue
            written.add(text)
            file = folder / f"{title}.srt"
            file.write_text(text, encoding="utf-8")
            group.append((file, title, disposition))
    return tracks + forced[:1]


def probe(source):
    """Return (subtitle streams, other streams)."""
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-of", "json", "-show_entries",
         "stream=index,codec_type,codec_name:stream_tags=language,title,dvdrip_version:stream_disposition",
         str(source)], capture_output=True, text=True)
    try:
        streams = json.loads(result.stdout)["streams"]
    except (ValueError, KeyError, TypeError):
        raise SubtitleError(f"ffprobe could not read {source}: {result.stderr.strip()}")
    subs = [s for s in streams if s["codec_type"] == "subtitle"]
    return subs, [s for s in streams if s["codec_type"] != "subtitle"]


def remux(source, target, others, layout):
    """Copy source to target with these subtitles, none of them on by default.

    layout lists streams to keep (dicts from probe) and new tracks
    (srt file, title, disposition, language), in the order players will show them."""
    command = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(source)]
    new = [item for item in layout if isinstance(item, tuple)]
    for file, *_ in new:
        command += ["-i", str(file)]
    for s in others:
        command += ["-map", f"0:{s['index']}"]
    options, made = [], 0
    for n, item in enumerate(layout):
        if isinstance(item, tuple):
            _, title, disposition, language = item
            made += 1
            command += ["-map", f"{made}:0"]
            options += [f"-metadata:s:s:{n}", f"language={language}", f"-metadata:s:s:{n}", f"title={title}",
                        f"-metadata:s:s:{n}", f"dvdrip_version={VERSION}"]
        else:
            command += ["-map", f"0:{item['index']}"]
            flags = item.get("disposition", {})
            disposition = "+".join(k for k in ("forced", "hearing_impaired") if flags.get(k)) or "0"
            if not tag(item, "title"):
                options += [f"-metadata:s:s:{n}", "title=DVD original"]
        options += [f"-disposition:s:{n}", disposition]
    command += ["-map_metadata", "0", "-map_chapters", "0", "-c", "copy", *options, str(target)]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise SubtitleError(f"ffmpeg could not add the subtitles: {result.stderr.strip()[-300:]}")

    # Compare every original stream, so a bad copy can never replace a good rip.
    kept = [(s["index"], n) for n, s in enumerate(others)]
    kept += [(s["index"], len(others) + n) for n, s in enumerate(layout) if not isinstance(s, tuple)]
    with ThreadPoolExecutor(2) as pool:
        before, after = pool.map(stream_hashes, (source, target), zip(*kept))
    if before != after:
        raise SubtitleError("the copy does not match the original, so the original was kept")


def convert(source, target, work):
    """Write target: source plus English text subtitles, with no subtitles on by default.

    Everything in source is copied unchanged. Returns the titles of the new
    tracks, or None if there was nothing to do and target was not written."""
    subs, others = probe(source)
    ours = [s for s in subs if s["codec_name"] == "subrip" and tag(s, "title") in TITLES]
    if any(tag(s, "dvdrip_version") == VERSION for s in ours):
        return None
    subs = [s for s in subs if s not in ours]  # text from an older version is made again
    pictures = [s for s in subs if s["codec_name"] == "dvd_subtitle"]
    if not pictures or any(s["codec_name"] == "subrip" and not tag(s, "dvdrip_version") for s in subs):
        return None
    tracks = [(*track, "eng") for track in text_tracks(source, pictures, work)]
    remux(source, target, others, tracks + subs)
    return [title for _, title, *_ in tracks]
