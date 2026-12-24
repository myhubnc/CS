#!/usr/bin/env python3
"""Turn an edit plan into a finished 1080x1920 video.

    python3 render.py plans/example.json
    python3 render.py plans/example.json --style dreamy

Plan: {"style": "punchy", "music": "music/song.mp3", "clips": [
  {"file": "footage/a.mov", "in": 2.0, "out": 4.5, "text": "caption"}]}
Optional per clip: speed (1), focus (0 left .. 1 right, 0.5), fit ("crop" or "blur"), mute (false)
Starry and passport styles draw animated graphics: the plan's "title" opens the first clip and "text" becomes
stacked words or an arrivals board ("COLOSSEUM | ROMA" highlights the right side). Passport clips can also take
"sticker" ("wow") and "photos" ([{"file": ..., "at": 2.0, "label": "trevi"}], up to 3).
Optional per plan: music_start (0), music_volume (0.5), wordCaptions (false)

wordCaptions shows speech one word at a time, timed by catalog/catalog.json, so run
catalog.py --transcribe first. On clips with speech, "text" then becomes a title higher up.
"""
import argparse, json, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image, ImageFont, ImageOps
import overlay
from catalog import probe

W, H, FPS = 1080, 1920, 30
TEXT_WIDTH = 820         # keeps captions clear of the app's right-hand buttons
CAPTION_CENTER = 0.62    # and above the username/description area
TITLE_CENTER = 0.25
ROOT = Path(__file__).parent


def ffmpeg(*args, feed=None):
    cmd = ["ffmpeg", "-v", "error", "-y", *map(str, args)]
    if feed is None:
        subprocess.run(cmd, check=True)
        return
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as p:
        try:
            for chunk in feed:
                p.stdin.write(chunk)
        except BrokenPipeError:  # ffmpeg stopped early; its exit code says whether that was an error
            pass
    if p.returncode:
        raise SystemExit("ffmpeg failed")


def wrap(text, font):
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split():
            if line and font.getlength(f"{line} {word}") > TEXT_WIDTH:
                lines.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        lines.append(line)
    return [l for l in lines if l]


def caption_filters(text, style, tmp, tag, center=CAPTION_CENTER, during=None):
    fontfile = overlay.fontfile(style["font"])
    text = text.upper() if style["uppercase"] else text
    size = style["size"]
    widest = max((ImageFont.truetype(fontfile, size).getlength(w) for w in text.split()), default=0)
    if widest > TEXT_WIDTH:
        size = int(size * TEXT_WIDTH / widest)
    lines = wrap(text, ImageFont.truetype(fontfile, size))
    pitch = round(size * (1.5 if style["box"] else 1.2))
    top = round(H * center - pitch * len(lines) / 2)
    out = []
    for i, line in enumerate(lines):
        textfile = tmp / f"{tag}_{i}.txt"
        textfile.write_text(line)
        f = (f"drawtext=fontfile={fontfile}:textfile={textfile}:expansion=none:fontsize={size}:"
             f"fontcolor={style['color']}:borderw={style['outline']}:bordercolor=black:"
             f"x=(w-tw)/2:y={top + i * pitch}:y_align=font")
        if style["box"]:
            f += f":box=1:boxcolor={style['box']}:boxborderw={size // 5}"
        if during:
            f += f":enable='gte(t,{during[0]:.3f})*lt(t,{during[1]:.3f})'"
        out.append(f)
    return out


def load_words(plan):
    """Word timings for each file in the plan, from the catalog."""
    path = ROOT / "catalog" / "catalog.json"
    entries = json.loads(path.read_text()) if path.exists() else []
    found = {Path(e["file"]).resolve(): e for e in entries}
    words = {}
    for file in {c["file"] for c in plan["clips"]}:
        entry = found.get(Path(file).resolve())
        if not entry or (entry["has_audio"] and "words" not in entry):
            raise SystemExit(f"No word timings for {file}. Run: python3 catalog.py footage --transcribe")
        words[file] = entry.get("words", [])
    return words


def spoken(words, start, end, speed):
    """Words said inside the cut, as (text, from, to) in finished-clip seconds.
    Each word stays up until the next one, unless there is a real pause."""
    inside = [w for w in words if start <= (w["in"] + w["out"]) / 2 < end]
    out = []
    for i, w in enumerate(inside):
        until = min(w["out"] + 0.5, inside[i + 1]["in"] if i + 1 < len(inside) else end)
        out.append((w["text"].strip(" ,.;:"), max(0, w["in"] - start) / speed, (until - start) / speed))
    return [w for w in out if w[0] and w[2] > w[1]]


def load_photos(clip, style, tmp, i):
    cards = []
    photos = clip.get("photos", [])[:3]
    for n, p in enumerate(photos):
        still = tmp / f"photo{i}_{n}.png"
        ffmpeg("-ss", p.get("at", 0), "-i", p["file"], "-frames:v", 1, "-vf", "scale=720:-2", still)
        width = {1: 480, 2: 400, 3: 280}[len(photos)]
        picture = ImageOps.fit(Image.open(still), (width, round(width * 1.25)))
        cards.append(overlay.photo_card(picture, p.get("label"), style["colors"]))
    return cards


def render_clip(clip, style, tmp, i, words=(), title=None):
    """Cut one clip to a uniform segment. Returns (path, length in seconds)."""
    src = Path(clip["file"])
    info = probe(src)
    speed = clip.get("speed", 1)
    start, end = clip.get("in", 0), min(clip.get("out", info["duration"]), info["duration"])
    if not 0.25 <= speed <= 4:
        raise SystemExit(f"Clip {i + 1}: speed must be between 0.25 and 4")
    frames = round((end - start) / speed * FPS)
    if frames < 1:
        raise SystemExit(f"Clip {i + 1} ({src}): nothing between {start}s and {end}s (video is {info['duration']}s)")
    length = frames / FPS

    pre = [f"setpts=(PTS-STARTPTS)/{speed}", f"fps={FPS}"]
    if info["hdr"]:  # iPhones shoot HDR by default; without this it comes out washed out
        pre.append("zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,"
                   "tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv")
    pre.append("format=yuv420p")
    cover = f"scale={W}:{H}:force_original_aspect_ratio=increase"
    if clip.get("fit", "crop") == "blur":
        framing = (f"split[a][b];[a]{cover},crop={W}:{H},boxblur=40:2,eq=brightness=-0.1[bg];"
                   f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2")
    else:
        framing = f"{cover},crop={W}:{H}:(iw-ow)*{clip.get('focus', 0.5)}:(ih-oh)/2"
    post = [style["grade"]]
    said = [] if clip.get("mute") else spoken(words, start, end, speed)
    if clip.get("text") and not style.get("graphics"):
        post += caption_filters(clip["text"], style, tmp, i, TITLE_CENTER if said else CAPTION_CENTER)
    for n, (word, begin, until) in enumerate(said):
        post += caption_filters(word, style, tmp, f"{i}_w{n}", during=(begin, until))
    post += ["setsar=1", "tpad=stop_mode=clone:stop_duration=1", "format=yuv420p"]
    drawn = style.get("graphics") and (title or any(clip.get(k) for k in ("text", "sticker", "photos")))
    out_label = "base" if drawn else "v"
    graph = f"[0:v]{','.join(pre)},{framing},{','.join(post)}[{out_label}];"

    inputs = ["-ss", start, "-t", end - start, "-i", src]
    if info["has_audio"] and not clip.get("mute"):
        tempo, rest = [], speed
        while rest < 0.5:
            tempo.append("atempo=0.5"); rest /= 0.5
        while rest > 2:
            tempo.append("atempo=2"); rest /= 2
        tempo.append(f"atempo={rest}")
        # tiny fades stop clicks at the cuts
        graph += (f"[0:a]asetpts=PTS-STARTPTS,{','.join(tempo)},aresample=48000,aformat=channel_layouts=stereo,"
                  f"afade=t=in:d=0.02,afade=t=out:st={max(0, length - 0.02)}:d=0.02,apad[a_out]")
    else:
        graph += "anullsrc=r=48000:cl=stereo[a_out]"
    out = tmp / f"seg{i}.mov"
    if drawn:
        graph += ";[base][1:v]overlay=eof_action=repeat:format=auto,format=yuv420p[v]"
        inputs += ["-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", FPS, "-i", "-"]
        photos = load_photos(clip, style, tmp, i)
        pictures = (overlay.frame_at(n / FPS, clip, style, title, photos, i).tobytes() for n in range(frames))
    else:
        pictures = None
    ffmpeg(*inputs, "-filter_complex", graph, "-map", "[v]", "-map", "[a_out]", "-t", length,
           "-c:v", "libx264", "-preset", "veryfast", "-crf", 14, "-video_track_timescale", 15360,
           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-c:a", "pcm_s16le", out, feed=pictures)
    return out, length


def render(plan, style, out):
    if not plan.get("clips"):
        raise SystemExit("The plan has no clips")
    words = load_words(plan) if plan.get("wordCaptions") else {}
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        with ThreadPoolExecutor(3) as pool:
            segments = list(pool.map(
                lambda ic: render_clip(ic[1], style, tmp, ic[0], words.get(ic[1]["file"], ()),
                                       plan.get("title") if ic[0] == 0 and style.get("graphics") else None),
                enumerate(plan["clips"])))
        inputs = [a for path, _ in segments for a in ("-i", path)]
        n, total = len(segments), segments[0][1]
        fade = min([style["crossfade"]] + [length / 3 for _, length in segments])
        if fade and n > 1:
            graph, v, a = "", "0:v", "0:a"
            transition = style.get("transition", "fade")
            if transition == "split":  # next clip opens from a crisp center strip; P runs 1 to 0
                transition = "custom:expr='if(lt(abs(X-W/2),W/2*(1-P*P)),B,A)'"
            for i, (_, length) in enumerate(segments[1:], 1):
                graph += (f"[{v}][{i}:v]xfade=transition={transition}:duration={fade}:offset={total - fade}[v{i}];"
                          f"[{a}][{i}:a]acrossfade=d={fade}[a{i}];")
                v, a, total = f"v{i}", f"a{i}", total + length - fade
        else:
            total = sum(length for _, length in segments)
            graph = "".join(f"[{i}:v][{i}:a]" for i in range(n)) + f"concat=n={n}:v=1:a=1[vc][ac];"
            v, a = "vc", "ac"
        if plan.get("music"):
            inputs += ["-ss", plan.get("music_start", 0), "-i", plan["music"]]
            # music dips automatically whenever the footage has sound
            graph += (f"[{a}]asplit[voice][key];[{n}:a]aresample=48000,aformat=channel_layouts=stereo,"
                      f"volume={plan.get('music_volume', 0.5)},apad[m];"
                      f"[m][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck];"
                      f"[voice][duck]amix=inputs=2:duration=first:normalize=0,"
                      f"afade=t=out:st={max(0, total - 0.6)}:d=0.6[mix];")
            a = "mix"
        graph += f"[{v}]format=yuv420p[vout];[{a}]loudnorm=I=-14:TP=-1.5,aresample=48000[aout]"
        out.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg(*inputs, "-filter_complex", graph, "-map", "[vout]", "-map", "[aout]", "-t", total,
               "-c:v", "libx264", "-preset", "medium", "-crf", 19, "-c:a", "aac", "-b:a", "192k",
               "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
               "-movflags", "+faststart", out)
    print(f"{out}  {total:.1f}s")


def main():
    styles = json.loads((ROOT / "styles.json").read_text())
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan", type=Path)
    ap.add_argument("--style", choices=styles, help="override the plan's style")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    plan = json.loads(args.plan.read_text())
    name = args.style or plan.get("style", "punchy")
    if name not in styles:
        raise SystemExit(f"Unknown style {name!r}. Choose from: {', '.join(styles)}")
    render(plan, styles[name], args.out or Path("output") / f"{args.plan.stem}-{name}.mp4")


if __name__ == "__main__":
    main()
