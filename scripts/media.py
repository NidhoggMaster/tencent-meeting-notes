"""Local media helpers for tencent-meeting-notes. Python 3.9+, FFmpeg."""
import argparse
import json
import math
import subprocess
from pathlib import Path


def probe(path):
    data = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_entries",
        "format=duration,format_name:stream=index,codec_type,codec_name,width,height,duration,bit_rate:stream_disposition=attached_pic",
        "-of", "json", str(Path(path).resolve())
    ]))
    tracks = [s for s in data["streams"] if not s.get("disposition", {}).get("attached_pic")]
    seconds = float(data["format"].get("duration", 0))
    if not math.isfinite(seconds) or seconds <= 0 or not tracks:
        raise ValueError("没有有效时长或媒体流")
    return dict(seconds=seconds, format=data["format"]["format_name"],
                video=[s for s in tracks if s["codec_type"] == "video"],
                audio=[s for s in tracks if s["codec_type"] == "audio"])


def convert(source, dest, args, before=()):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n",
                    "-protocol_whitelist", "file", *before, "-i", str(source.resolve()),
                    *args, "-" if dest is None else str(dest.resolve())], check=True)


def parse_time(s):
    fields = s.split(":")
    if len(fields) > 3:
        raise ValueError(s)
    value = 0
    for part in fields:
        v = float(part)
        if not math.isfinite(v) or v < 0:
            raise ValueError(s)
        value = value * 60 + v
    return value


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path)
    ap.add_argument("--out", type=Path, default=Path("work"))
    ap.add_argument("--at", nargs="+", type=parse_time, help="秒或 MM:SS，可用小数")
    ap.add_argument("--overview", type=int, metavar="SECONDS", help="每格秒数，按关键帧取近似画面")
    ap.add_argument("--audio", choices=["original", "mp3", "both"])
    ap.add_argument("--video-index", type=int, default=0)
    ap.add_argument("--audio-index", type=int, default=0)
    ap.add_argument("--check", action="store_true", help="全片解码校验")
    args = ap.parse_args()
    src, out = args.source, args.out
    info = probe(src)
    print(json.dumps(info, ensure_ascii=False))
    if not (args.at or args.overview is not None or args.audio or args.check):
        return
    out.mkdir(parents=True, exist_ok=True)
    duration = info["seconds"]
    if args.check:
        # The null muxer rounds variable-rate screen PTS. Check decoding at source precision.
        args_check = ["-map", "0:V?", "-map", "0:a?"]
        if info["video"]:
            args_check += ["-fps_mode", "passthrough", "-enc_time_base:v", "demux"]
        convert(src, None, args_check + ["-f", "null"])
    if args.at or args.overview is not None:
        if not 0 <= args.video_index < len(info["video"]):
            ap.error("无此视频轨")
        select = ["-map", "0:" + str(info["video"][args.video_index]["index"]), "-an"]
        prefix = f"{src.stem}-v{args.video_index}"
        if args.overview is not None:
            step = args.overview
            if step < 1:
                ap.error("间隔必须为正整数")
            # Offline index only. Seek the original stream again for exact quotations.
            vf = (f"fps=1/{step}:start_time=0:round=up,scale=384:216:force_original_aspect_ratio=decrease,"
                  "pad=384:216:(ow-iw)/2:(oh-ih)/2,tile=4x4:padding=2")
            pattern = out / f"{prefix}-grid-{step}s-%04d.jpg"
            if list(out.glob(f"*-grid-{step}s-*.jpg")):
                ap.error("已有同间隔索引，请另选目录")
            convert(src, pattern, select + ["-vf",vf,"-fps_mode","vfr","-q:v","3"],
                    ["-skip_frame","nokey"])
            print(f"每张 16 格，按行读取。第 n 张第 k 格约在 ((n-1)*16+k-1)*{step} 秒；另查片尾。")
        for t in args.at or []:
            if t >= duration:
                ap.error(f"{t} 秒超出时长")
            dest = out / f"{prefix}-{t:010.3f}s.png"
            convert(src, dest, select + ["-frames:v","1","-update","1"], ["-ss",str(t)])
            if not dest.is_file() or not dest.stat().st_size:
                raise ValueError("未抽到帧，检查视频流的结束时间")
            print(dest)
    if args.audio:
        if not 0 <= args.audio_index < len(info["audio"]):
            ap.error("无此音轨")
        track = info["audio"][args.audio_index]
        select = ["-map", "0:" + str(track["index"]), "-vn"]
        jobs = []
        if args.audio in ("both", "original"):
            ext = "m4a" if track["codec_name"] in ("aac", "alac") else "mka"
            jobs.append((ext, ["-c:a","copy"]))
        if args.audio in ("both", "mp3"):
            jobs.append(("64k.mp3", ["-ac","1","-c:a","libmp3lame","-b:a","64k"]))
        for ext, opts in jobs:
            dest = out / f"{src.stem}-a{args.audio_index}.{ext}"
            convert(src, dest, select + opts)
            result = probe(dest)
            if not result["audio"] or abs(result["seconds"]-duration) > 2:
                raise ValueError("音轨时长需要复核")
            print(dest, result["seconds"])


if __name__ == "__main__":
    main()
