# personal-library-dvd-rip

Rip DVDs I own to lossless MKV files.

## Setup (Ubuntu)

```bash
./scripts/install-tools.sh
```

This installs MakeMKV, ffmpeg, HandBrakeCLI and Tesseract. It asks for your sudo password
and for you to accept MakeMKV's licence agreement. MakeMKV rips DVDs without a
key, but each version stops working about 60 days after release. To update it,
follow the note at the top of the script.

## Use

```bash
./dvdrip scan                       # list the titles on the disc
./dvdrip rip --name "The Matrix"    # choose titles, rip, check, eject
./dvdrip rip --title 1 --title 2    # rip specific titles without asking
```

Files go to `~/Videos/dvd-rips/<name>/`. Change that with `--out`.

## Subtitles

DVD subtitles are low-resolution pictures. After each rip, `dvdrip` reads the
English ones with Tesseract, on this computer, and adds them as text, which
players draw sharply and let you restyle. For movies you have already ripped:

```bash
./dvdrip subs ~/Videos/dvd-rips/*/*.mkv
```

DVDs often cut a sentence over several subtitles. Those are joined and shown by
sentence, with at most 2 lines of 42 characters and about 7 seconds at a time.

Running `subs` again skips files that are up to date, and redoes text made by an
older version of this tool.

No subtitles are on by default. Pick one in your player:

- **English**: dialogue.
- **English (SDH)**: dialogue, speaker names and sounds, if the disc has them.
- **English (foreign dialogue only)**: only the lines the disc marks as always
  shown, usually translations. It is flagged "forced", so some players show it
  by themselves.
- **DVD original**: the untouched pictures from the disc, in every language.

The text is nearly exact but not perfect. Accents in foreign words can be lost.

## Chinese + English subtitles

`dvdrip` can translate the English text into Chinese with a language model that
runs on this computer. Nothing is sent anywhere. Set it up once (a 19.5 GB
download; it needs about 22 GB of free memory while it works):

```bash
./scripts/install-translator.sh
```

Then, for any movie that has English text subtitles:

```bash
./dvdrip translate "Movie.mkv"                # Simplified Chinese
./dvdrip translate --to zh-hant "Movie.mkv"   # Traditional Chinese
```

This adds one track, "Chinese + English": Chinese on top, and smaller English
below. It uses the ASS format, which allows two text sizes; this was checked in
Plex on Apple TV. If it is interrupted, run it again and it carries on. The track
is off by default, like the others. It is a machine translation, so expect some mistakes.

## Upscaling

Planned for a separate Windows PC. See [docs/upscaling.md](docs/upscaling.md).

## Phone notifications (optional)

`dvdrip rip` can notify your phone when it finishes or fails, using
[ntfy](https://ntfy.sh). Put a topic URL in `~/.config/dvdrip/ntfy-url`, subscribe
to the same topic in the ntfy app, then run `./dvdrip notify-test`.

Use a long random topic name and keep it out of this repo: anyone who knows it
can read the messages, which include the name you gave the rip.

## Test

```bash
python3 -m unittest discover tests
```
