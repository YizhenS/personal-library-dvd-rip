"""Add Chinese + English subtitles, translated by a language model on this computer.

Uses llama.cpp and Tencent's Hy-MT3 translation model. Nothing is sent to the internet.
"""
import hashlib
import json
import os
import re
import socket
import subprocess
import time
import urllib.request
from collections import Counter
from pathlib import Path

import dual
import subtitles
from sentences import plain, several_speakers
from subtitles import SubtitleError

SERVER = Path.home() / ".local/share/dvdrip/llama.cpp/llama-server"
MODEL = Path.home() / "models/Hy-MT3-30B-A3B-Q4_K_M.gguf"
CACHE = Path.home() / ".cache/dvdrip"
# code: (name for the model, track title, font on Apple devices; others pick their own)
LANGUAGES = {
    "zh": ("Simplified Chinese", "Chinese + English", "PingFang SC"),
    "zh-hant": ("Traditional Chinese", "Chinese (Traditional) + English", "PingFang TC"),
}
BATCH = 24  # lines translated together
OLD_TITLES = ("Chinese (Simplified)", "Chinese (Traditional)")  # tracks from earlier versions
CONTEXT = 6  # earlier lines shown with their translation


class Model:
    """Runs the model on a free local port. It starts at the first question."""

    def __init__(self):
        self.process = None
        self.log = CACHE / "llama-server.log"

    def __enter__(self):
        return self

    def __exit__(self, *error):
        if self.process:
            self.process.terminate()
            self.process.wait()

    def start(self):
        for path, what in ((SERVER, "llama.cpp"), (MODEL, "The translation model")):
            if not path.exists():
                raise SubtitleError(f"{what} is missing: {path}. Run scripts/install-translator.sh.")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        CACHE.mkdir(parents=True, exist_ok=True)
        command = [str(SERVER), "-m", str(MODEL), "--host", "127.0.0.1", "--port", str(port),
                   "-c", "8192", "-np", "1", "-t", str(os.cpu_count() or 4), "--jinja",
                   "--cache-ram", "0"]  # its cache of old prompts takes 8 GB and is no use here
        with open(self.log, "w") as output:
            self.process = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT)
        deadline = time.time() + 600
        while True:
            try:
                urllib.request.urlopen(f"{self.url}/health", timeout=5).close()
                return
            except OSError:
                if self.process.poll() is not None or time.time() > deadline:
                    raise SubtitleError(f"The translation model did not start. See {self.log}")
                time.sleep(1)

    def ask(self, prompt, temperature=0.2):
        if not self.process:
            self.start()
        body = {"messages": [{"role": "user", "content": prompt}], "temperature": temperature,
                "seed": 1, "max_tokens": 2048}
        request = urllib.request.Request(f"{self.url}/v1/chat/completions", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=1200) as reply:
                return json.load(reply)["choices"][0]["message"]["content"]
        except (OSError, ValueError, KeyError) as error:
            raise SubtitleError(f"The translation model failed: {error}. See {self.log}")


def numbered(reply):
    """{number: text} from lines such as '[3] text'."""
    return {int(n): text.strip() for n, text in re.findall(r"^\s*\[(\d+)\][ \t]*(.*)$", reply, re.M)}


def acceptable(source, text):
    """Whether a translation looks complete: it is Chinese, and not far too long."""
    if not text:
        return False
    if not re.search(r"[a-z]", source):  # numbers, or shouted words that can stay as they are
        return True
    return bool(re.search(r"[\u4e00-\u9fff]", text)) and len(text) <= 2 * len(source) + 10


def find_names(lines):
    """Names that come up several times: capitals in the middle of a sentence."""
    count, lower = Counter(), set()
    for line in lines:
        lower.update(re.findall(r"\b[a-z]+\b", line))
        for name in re.findall(r"(?<=[a-z,] )[A-Z][a-z]+(?: [A-Z][a-z]+)*", line):
            count[name] += 1
    return [n for n, c in count.most_common(60) if c > 1 and n.lower() not in lower]


def scenes(cues):
    """Split line numbers into batches, cutting at the longest silence available."""
    start = 0
    while start < len(cues):
        end = min(start + BATCH, len(cues))
        if end < len(cues):
            end = max(range(start + BATCH // 2, end + 1), key=lambda n: cues[n][0] - cues[n - 1][1])
        yield start, end
        start = end


def clean(text):
    """Remove the spaces the model sometimes puts around names; Chinese has none."""
    wide = r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef“”‘’…]"
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(rf"(?<={wide}) | (?={wide})", "", text)


def translate(cues, language, film, ask, saved, save):
    """Translate (start, end, text) cues. saved maps finished line numbers to text."""
    lines, owner = [], []  # each speaker gets a line of their own
    for n, (_, _, text) in enumerate(cues):
        text = plain(text)
        for part in text.split("\n-") if several_speakers(text) else [text]:
            lines.append(" ".join(part.lstrip("-").split() if several_speakers(text) else part.split()))
            owner.append(n)
    times = [cues[n] for n in owner]

    if "names" not in saved:
        names = find_names(lines)
        reply = ask(f"""Translate each name from the film "{film}" into {language}, as used in film subtitles.
Every line starts with a number in brackets. Output exactly one line per number, with only the translated name.

""" + "\n".join(f"[{n}] {name}" for n, name in enumerate(names, 1))) if names else ""
        found = numbered(reply)
        saved["names"] = {name: found[n] for n, name in enumerate(names, 1) if found.get(n)}
        save()
    names = saved["names"]

    def request(batch, temperature=0.2):
        source = "\n".join(f"[{k}] {lines[n]}" for k, n in enumerate(batch, 1))
        used = [f"{a} translates to {b}" for a, b in names.items() if re.search(rf"\b{re.escape(a)}\b", source)]
        before = [f"{lines[n]} => {saved[str(n)]}" for n in range(max(0, batch[0] - CONTEXT), batch[0])]
        prompt = f'[Background Information]\nThese are consecutive subtitles from the film "{film}".\n'
        if used:
            prompt += "\nReference the following translations:\n" + "\n".join(used) + "\n"
        if before:
            prompt += "\nThe lines just before, already translated:\n" + "\n".join(before) + "\n"
        prompt += f"""
[Translation Tasks]
1. Translate the subtitles below into {language} as natural, concise, spoken film subtitles.
2. Every line starts with a number in brackets. Keep each number, output exactly one line per number, and never merge, split or skip lines.
3. Output only the translated lines.

[Source Text]
{source}"""
        return numbered(ask(prompt, temperature))

    began, fresh = time.time(), 0
    for start, end in scenes(times):
        todo = [n for n in range(start, end) if str(n) not in saved]
        if not todo:
            continue
        reply = request(todo)
        if len(reply) == len(todo):
            saved.update({str(n): reply[k] for k, n in enumerate(todo, 1) if acceptable(lines[n], reply.get(k, ""))})
        for n in todo:  # ask again, one by one, for anything missing or odd
            for temperature in (0.2, 0.7, 1.0):
                if str(n) in saved:
                    break
                text = request([n], temperature).get(1, "")
                if acceptable(lines[n], text):
                    saved[str(n)] = text
            saved.setdefault(str(n), lines[n])
        save()
        fresh += len(todo)
        left = (time.time() - began) / fresh * (len(lines) - end)
        print(f"\r  Translated {end} of {len(lines)} lines, about {left / 60:.0f} min left   ", end="", flush=True)
    print()

    speech = [[] for _ in cues]
    for i, n in enumerate(owner):
        speech[n].append(clean(saved[str(i)]))
    untranslated = [lines[i] for i in range(len(lines)) if saved[str(i)] == lines[i] and re.search("[a-z]", lines[i])]
    return [(a, b, "\n".join("-" + p for p in parts) if len(parts) > 1 else parts[0])
            for (a, b, _), parts in zip(cues, speech)], untranslated


def read_srt(path, index):
    result = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-map", f"0:{index}",
                             "-f", "srt", "-"], capture_output=True, text=True, encoding="utf-8")
    cues = []
    for block in result.stdout.strip().split("\n\n"):
        _, stamps, *text = block.split("\n")
        start, end = (sum(float(x) * m for x, m in zip(s.replace(",", ".").split(":"), (3600, 60, 1)))
                      for s in stamps.split(" --> "))
        cues.append((start, end, "\n".join(text)))
    return cues


def add_translation(source, target, work, code):
    """Write target: source plus a translated track. Returns lines left in English."""
    language, title, font = LANGUAGES[code]
    subs, others = subtitles.probe(source)
    english = [s for s in subs if s["codec_name"] == "subrip" and subtitles.tag(s, "title") in subtitles.TITLES[:2]]
    if not english:
        raise SubtitleError("there are no English text subtitles to translate. Run dvdrip subs first.")
    english.sort(key=lambda s: subtitles.TITLES.index(subtitles.tag(s, "title")))
    cues = read_srt(source, english[0]["index"])
    film = source.stem
    key = hashlib.sha256(json.dumps([cues, language, film, MODEL.name]).encode()).hexdigest()[:16]
    progress = CACHE / f"translation-{key}.json"
    CACHE.mkdir(parents=True, exist_ok=True)
    saved = json.loads(progress.read_text()) if progress.exists() else {}

    def save():  # so that an interrupted run can carry on
        new = progress.with_suffix(".tmp")
        new.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
        new.replace(progress)

    with Model() as model:
        translated, untranslated = translate(cues, language, film, model.ask, saved, save)
    file = Path(work, "translation.ass")
    file.write_text(dual.ass(dual.pair(cues, translated), font), encoding="utf-8")
    keep = [s for s in subs if subtitles.tag(s, "title") not in (title, *OLD_TITLES)]
    place = keep.index(english[0]) + 1  # right after English
    subtitles.remux(source, target, others, [*keep[:place], (file, title, "0", "chi"), *keep[place:]])
    return untranslated
