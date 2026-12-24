"""Save an authorized Tencent recording URL from stdin without logging credentials."""
import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from media import probe


def parse(raw):
    raw = raw.strip()
    if "### Result" in raw:
        raw = raw.split("### Result",1)[1].lstrip()
    data = [raw] if raw.startswith("https://") else json.JSONDecoder().raw_decode(raw)[0]
    if isinstance(data,str):
        data = [data]
    if not isinstance(data,list):
        raise ValueError
    tracks = {}
    for entry in data:
        d = {"url":entry} if isinstance(entry,str) else entry
        url = d["url"]
        if not url or url.startswith("blob:"):
            continue
        u = urlsplit(url)
        host = u.hostname or ""
        if (u.scheme != "https" or u.username is not None or u.password is not None
                or u.port not in (None,443) or re.search(r"[\x00-\x20\\]",url)
                or not re.fullmatch(r"[a-z0-9.-]+",host)
                or not host.endswith((".meeting.tencent.com",".file.myqcloud.com"))
                or not u.path.lower().endswith(".mp4")):
            continue
        kind = "screen" if u.path.lower().endswith("_screen.mp4") else (
            "speaker" if u.path.lower().endswith("_speaker.mp4") else "other")
        key = (host,u.path)
        visible = d.get("visible") is True
        if key not in tracks or visible:
            tracks[key] = (kind,visible,url)
    return list(tracks.values())


def choose(tracks, index):
    if index is not None:
        if 0 <= index < len(tracks):
            return tracks[index]
        raise ValueError
    screen = [t for t in tracks if t[0] == "screen"]
    if len(screen) == 1:
        return screen[0]
    if len(tracks)==1 and tracks[0][0] == "other":
        return tracks[0]
    raise ValueError


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def download(url,dest):
    if dest.exists() or dest.is_symlink() or dest.suffix.lower() != ".mp4":
        raise ValueError
    dest.parent.mkdir(parents=True,exist_ok=True)
    request = Request(url,headers={"Referer":"https://meeting.tencent.com/",
                                    "Accept-Encoding":"identity"})
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        part = Path(temp)/"recording.mp4"
        with build_opener(NoRedirect()).open(request,timeout=45) as resp, part.open("xb") as fp:
            if resp.status != 200 or resp.headers.get_content_type().startswith("text/"):
                raise ValueError
            length = int(resp.headers.get("Content-Length","0"))
            total = 0
            while True:
                block = resp.read(1024*1024)
                if not block:
                    break
                if not total and b"ftyp" not in block[:64]:
                    raise ValueError
                fp.write(block)
                total += len(block)
            if length and length != total:
                raise ValueError
        meta = probe(part)
        if not meta["video"] or "mp4" not in meta["format"]:
            raise ValueError
        os.link(part,dest)
        print(f"{total} bytes | {meta['seconds']:.3f}s | audio={len(meta['audio'])}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path)
    p.add_argument("--authorized-save",action="store_true",help="已确认允许保存该录制")
    p.add_argument("--index",type=int)
    p.add_argument("--list",action="store_true")
    args = p.parse_args()
    if not args.list and not (args.authorized_save and args.out):
        p.error("保存需要 --authorized-save 和 --out 新文件.mp4")
    try:
        tracks = parse(sys.stdin.read(1048576))
    except Exception:
        p.error("输入应为媒体链接或播放器候选 JSON，请检查页面状态")
    if not tracks:
        p.error("未找到可用的腾讯 MP4 地址，请使用官方导出或本地文件")
    for n,(kind,visible,_) in enumerate(tracks):
        print(f"{n}  {kind}  visible={visible}")
    if args.list:
        return
    try:
        kind,_,url = choose(tracks,args.index)
    except ValueError:
        p.error("没有唯一共享画面。核对录制分段或轨道后用 --index 指定，勿误选发言人。")
    print(f"selected={kind}",flush=True)
    try:
        download(url,args.out)
    except HTTPError as err:
        p.error(f"服务器返回 HTTP {err.code}，请检查有效期与保存权限，或改用官方导出")
    except Exception:
        p.error("未完成保存，请检查新文件名、连接、磁盘空间和媒体格式")


if __name__ == "__main__":
    main()
