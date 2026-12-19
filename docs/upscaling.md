# Upscaling on the Windows PC: plan and handoff

Status: not started. Nothing here has been run on the Windows PC yet.

## Goal

Upscale ripped movies on a Windows gaming PC (RTX 3070, 8 GB) and save a new file
next to the original. Never overwrite the rip: it is the lossless master.

`dvdrip` and `subtitles.py` run on the Linux PC that has the DVD drive. Only the
upscaling runs on Windows. Movies are not in git; copy the MKV over separately.

## The first movie, as measured

Eat Pray Love (2010), 5.7 GB, 2h20m:

- MPEG-2, stored as 720x480 with non-square pixels, shown as about 853x480.
- Black bars at top and bottom. The picture is `crop=720:462:0:10`, about 1.85:1.
- Progressive film at 24000/1001 (23.976) fps, 201,561 frames. The file header says
  29.97 because of repeat flags. **Do not deinterlace**, and make sure the tool
  does not output 29.97 fps with duplicated frames.
- No colour tags. NTSC DVDs normally use BT.601 (smpte170m); HD players assume
  BT.709. Convert and tag the colours, or they will shift.
- 3 audio tracks, 7 subtitle tracks (3 text, 4 DVD pictures) and chapters.

Check these again for each movie. Other discs can be interlaced or have other bars.

## Target

Start with 1080p: 1920x1040 after cropping and correcting the pixel shape. That is
already about 6 times the stored pixels. Try 4K on a short clip only, and keep it
only if it looks better on the actual TV.

## Tools to compare

1. RTX Video Super Resolution in VLC: upscales during playback, makes no file. This
   is the baseline that a slow encode has to beat.
2. Video2X (free, has a Windows build, runs Real-ESRGAN through Vulkan). Use a
   model for real footage; many of its models are made for anime.
3. SeedVR2 (free, made for video). Find out whether it fits in 8 GB and how fast.
4. Topaz Video (paid). Only if the free ones disappoint.

Time for the whole movie is 201,561 frames / speed: 10 fps is 5.6 hours, 1 fps is
56 hours. Measure the speed on a clip before choosing.

## Steps

1. Check the GPU driver, free disk space, Python and ffmpeg.
2. Cut three 20-second clips: a close-up face, a dark scene, a wide shot with motion.
3. Run each tool on the same clips. Compare side by side with a plain Lanczos
   resize. Look for waxy skin, invented detail and flicker. Let the user choose.
4. Script the chosen tool: crop, correct the pixel shape, upscale, encode to 10-bit
   HEVC, then copy audio, text subtitles and chapters from the original MKV. Leave out
   the DVD picture subtitles, whose positions no longer match. Keep subtitles off by
   default and the "forced" flag on the foreign dialogue track.
5. Make it resumable, since a full run takes hours.
6. Check frame count, length and audio sync at the start, middle and end.
