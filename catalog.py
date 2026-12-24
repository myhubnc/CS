#!/usr/bin/env python3
"""Look at footage: for every video in a folder, write a contact sheet of
timestamped frames plus catalog.json (length, scene cuts, optional transcript).

    python3 catalog.py footage
    python3 catalog.py footage --transcribe
"""
import argparse, json, math, re, subprocess
from pathlib import Path

VIDEO = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
                         check=True, capture_output=True, text=True).stdout
    info = json.loads(out)
    video = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    if not video:
        raise ValueError(f"{path} has no video in it")
    return {
        "duration": round(float(info["format"]["duration"]), 2),
        "has_audio": any(s["codec_type"] == "audio" for s in info["streams"]),
        "hdr": video.get("color_transfer") in ("arib-std-b67", "smpte2084"),
    }


def scene_cuts(path):
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-an", "-vf",
                          "scale=320:-2,select='gt(scene,0.3)',showinfo", "-f", "null", "-"],
                         check=True, capture_output=True, text=True).stderr
    return [round(float(t), 2) for t in re.findall(r"pts_time:([\d.]+)", err)]


def contact_sheet(path, dest, duration):
    step = max(1.0, duration / 30)  # at most ~30 frames a sheet
    count = max(1, math.ceil(duration / step))
    vf = (f"fps=1/{step}:start_time=0:round=up,scale=240:426:force_original_aspect_ratio=decrease,"
          "pad=240:426:(ow-iw)/2:(oh-ih)/2,"
          "drawtext=text='%{pts\\:hms}':x=6:y=6:fontsize=22:fontcolor=white:box=1:boxcolor=black@0.7,"
          f"tile=6x{math.ceil(count / 6)}")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vf", vf, "-frames:v", "1", str(dest)], check=True)


def load_audio(path):
    """Audio as the 16 kHz mono floats the speech model expects."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.float32)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--out", type=Path, default=Path("catalog"))
    ap.add_argument("--transcribe", action="store_true", help="needs: pip install -r requirements.txt")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    model = None
    if args.transcribe:
        from faster_whisper import WhisperModel
        model = WhisperModel("base", compute_type="int8")

    catalog = []
    for path in sorted(p for p in args.folder.rglob("*") if p.suffix.lower() in VIDEO):
        info = probe(path)
        sheet = args.out / ("_".join(path.relative_to(args.folder).parts) + ".jpg")
        contact_sheet(path, sheet, info["duration"])
        entry = {"file": str(path), **info, "scene_cuts": scene_cuts(path), "sheet": str(sheet)}
        if model and info["has_audio"]:
            segments, _ = model.transcribe(load_audio(path), vad_filter=True, word_timestamps=True)
            segments = list(segments)
            entry["transcript"] = [{"in": round(s.start, 2), "out": round(s.end, 2), "text": s.text.strip()}
                                   for s in segments]
            entry["words"] = [{"in": round(float(w.start), 2), "out": round(float(w.end), 2), "text": w.word.strip()}
                              for s in segments for w in s.words]
        catalog.append(entry)
        print(f"{path}  {info['duration']}s  ->  {sheet}")
    (args.out / "catalog.json").write_text(json.dumps(catalog, indent=2))


if __name__ == "__main__":
    main()
