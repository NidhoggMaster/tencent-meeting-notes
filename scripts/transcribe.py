"""Transcribe locally or import Whisper JSON / timecoded MD / SRT."""
import argparse
import json
import math
import re
from pathlib import Path
from media import probe, parse_time


def stamp(t, sep="."):
    h, rem = divmod(round(t * 1000), 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02}:{m:02}:{s:02}{sep}{ms:03}"


def read_file(path):
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        return [(float(s["start"]), float(s["end"]), s["text"].strip())
                for s in json.loads(text)["segments"]]
    time = r"(\d+:\d\d:\d\d[.,]\d{1,3})"
    if path.suffix.lower() == ".srt":
        pat = time + r"\s*-->\s*" + time + r"[ \t]*\n(.+?)(?=\n\s*\n|\Z)"
        rows = re.findall(pat, text, re.S)
        if len(rows) != text.count("-->"):
            raise ValueError("无法解析部分字幕")
    else:
        pat = r"^\[" + time + r"\s*[–—-]\s*" + time + r"\][ \t]*(.+)$"
        rows = re.findall(pat, text, re.M)
        if len(rows) != len(re.findall(r"^\[\d+:", text, re.M)):
            raise ValueError("部分时间码无法解析")
    return [(parse_time(a.replace(",",".")), parse_time(b.replace(",",".")),
             " ".join(t.strip().splitlines())) for a,b,t in rows]


def recognize(args):
    if args.engine == "mlx":
        import mlx_whisper
        result = mlx_whisper.transcribe(
            str(args.source.resolve()), path_or_hf_repo=args.model or "mlx-community/whisper-large-v3-turbo",
            language=args.lang, verbose=False, word_timestamps=True,
            condition_on_previous_text=False, no_speech_threshold=0.4,
            hallucination_silence_threshold=1.0)
        return [(s["start"], s["end"], s["text"].strip()) for s in result["segments"]]
    from faster_whisper import WhisperModel
    model = WhisperModel(args.model or "large-v3-turbo", device="cpu", compute_type="int8")
    segments, _ = model.transcribe(str(args.source.resolve()), language=args.lang,
                                   condition_on_previous_text=False, word_timestamps=True,
                                   vad_filter=True)
    return [(s.start,s.end,s.text.strip()) for s in segments]


def audit(rows, length):
    if not rows:
        raise ValueError("没有识别到带时间的语句")
    issues, prev, last_start = [], 0, -1
    for i,(a,b,t) in enumerate(rows):
        if not (math.isfinite(a) and math.isfinite(b) and 0 <= a < b and
                a >= last_start and round(1000*a) < round(1000*b) and t.strip()):
            raise ValueError(f"第 {i+1} 段为空或时间异常，请核实原始结果")
        if a-prev > 5:
            issues.append(f"{stamp(prev)}–{stamp(a)} 空档")
        if a < prev-0.1:
            issues.append(f"{stamp(a)} 时间重叠")
        if re.search(r"(.)\1{5,}|(.{2,18})\2{3,}|�",t) or (
                i >= 2 and t == rows[i-1][2] == rows[i-2][2]):
            issues.append(f"{stamp(a)} 疑似重复或乱码")
        if b-a > 15 and len(t) < 10:
            issues.append(f"{stamp(a)} 长段文字过少")
        prev, last_start = max(prev,b), a
    if length and abs(prev-length) > 3:
        issues.append(f"末段与媒体时长差 {prev-length:.2f} 秒")
    return issues


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path)
    ap.add_argument("--engine", choices=["mlx","faster","import"], default="import")
    ap.add_argument("--model", help="本地模型目录或模型仓库标识")
    ap.add_argument("--lang", default="zh")
    ap.add_argument("--media", type=Path, help="导入时用来比对时长的媒体")
    ap.add_argument("--title", default="录制")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        ap.error("输出请使用独立空目录")
    if args.engine == "import":
        length = probe(args.media)["seconds"] if args.media else None
        rows = read_file(args.source)
    else:
        info = probe(args.source)
        length = info["seconds"]
        if not info["audio"]:
            ap.error("视频无音轨，请提供同一录制的音频")
        if len(info["audio"]) > 1:
            ap.error("请先用 media.py --audio-index N --audio original 选定音轨")
        rows = recognize(args)
    data = [{"start":float(a),"end":float(b),"text":t} for a,b,t in rows]
    (out/"segments.json").write_text(json.dumps({"segments":data},ensure_ascii=False),encoding="utf-8")
    issues = audit(rows, length)
    print(f"{len(rows)} segments | {stamp(rows[0][0])} – {stamp(rows[-1][1])} | {len(issues)} review")
    for issue in issues:
        print(issue)
    header = (f"# {args.title} · 逐字稿\n\n"
              f"共 {len(rows)} 段。时间按原媒体计。"
              + ("由已有时间码文本导入。" if args.engine == "import" else "由本机自动转写。")
              + "人名、数字及专业术语请对照原录制。\n\n")
    if issues:
        header += "> 以下时段需对照原录制复核。\n" + "".join("> - "+i+"\n" for i in issues) + "\n"
    md, plain, srt = [], [], []
    for i,(a,b,t) in enumerate(rows,1):
        md.append(f"[{stamp(a)} – {stamp(b)}] {t}")
        plain.append(t)
        srt.append(f"{i}\n{stamp(a,',')} --> {stamp(b,',')}\n{t}")
    for name, body in [("transcript.md",header+"\n\n".join(md)),
                       ("transcript.txt","\n".join(plain)),("transcript.srt","\n\n".join(srt))]:
        (out/name).write_text(body+"\n",encoding="utf-8")
    if issues:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
