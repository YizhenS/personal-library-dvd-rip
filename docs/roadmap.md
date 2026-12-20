# Roadmap

Goal: put a disc in the server, start everything from a web page, and end up with an
upscaled movie with good subtitles on the NAS.

    Rip -> Subtitles -> Ready to upscale -> Upscale to 1080p -> NAS
    (server)  (server)   (waiting folder)    (PC, RTX 3070)

## Chunks, in order

1. **Two subtitle choices**: "English" and "Chinese + English".
   Dual style: Chinese on top and larger, no commas or full stops (a space instead);
   English below and smaller. One line each, and a full sentence where it fits.
   Uses the ASS format for the two sizes. Checked in Plex on Apple TV: it works.
2. **Job queue**: one folder and one status record per movie. Each step reports
   percentage and time left, survives a restart, and can be retried.
   Runs rip -> English subtitles -> translation by itself.
3. **Dashboard, first version**: name and start a rip, current jobs with progress,
   number of movies ready to upscale, server CPU, memory and free disk space.
4. **Upscaling by hand on the PC**: choose the tool and settings. See upscaling.md.
   Does not depend on 1-3, so it can be done at any time.
5. **PC worker**: a small program on the PC asks the server for work, so the PC opens no
   ports. Reports online/offline, CPU, GPU and progress. Adds "Start upscale" to the dashboard.
6. **NAS**: copy the finished file, verify it, then tidy up the server.
7. **Later**: start a rip when a disc goes in, TV shows (several episodes per disc),
   music CDs (no subtitles or upscaling), waking the PC from sleep.

## Decisions so far

- Away from home: use Tailscale, which the server, PC and phone already have. Do not
  put the dashboard on the public internet.
- Keep the original rip until the upscaled copy is verified.
- Ripping can overlap with translation. Two translations cannot: each needs the whole CPU.
