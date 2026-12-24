# CS: vertical video editor

Makes 1080x1920 videos for Instagram and TikTok out of raw footage.

1. Put videos in `footage/` and songs in `music/` (neither is committed to git).
2. `python3 catalog.py footage` makes a timestamped contact sheet per video, so Claude can see
   what is in it. Add `--transcribe` for speech (`pip install -r requirements.txt` first).
3. Claude writes an edit plan in `plans/`: which moments, in what order, with what captions.
4. `python3 render.py plans/my-video.json` makes the video in `output/`.
   Add `--style dreamy` to see the same edit in another style.

Styles live in `styles.json`: `punchy`, `dreamy`, `talking`, `starry`, `passport`. Plan options are listed at the top of
`render.py`. `plans/example.json` shows the format; its footage is not included.

Needs ffmpeg, Python 3 and Pillow.

## Footage studio

`studio/index.html` is the private page for tagging, searching, sorting ideas, prompting and approving. It runs as a claude.ai
artifact, not from this folder. `CLAUDE.md` explains how Claude fills it with footage and makes approved videos.
