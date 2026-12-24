# 腾讯会议录制与讲座笔记

用 Codex 把获准保存的腾讯会议录制整理成带时间戳的中文逐字稿、字幕和讲座笔记。技能优先检查共享屏幕，避免把只有发言人姓名的画面当作课件。也可以直接从本地视频、音频或已有逐字稿开始。

## 安装

从 [Releases](https://github.com/NidhoggMaster/tencent-meeting-notes/releases/latest) 下载 `tencent-meeting-notes.zip`，把解压后的 `tencent-meeting-notes` 文件夹放到 `~/.codex/skills/`。确认 `~/.codex/skills/tencent-meeting-notes/SKILL.md` 存在，然后打开新的 Codex 会话。

媒体处理需要 Python 3.9+、FFmpeg（推荐 7 或更高版本）和 ffprobe。需要本地转写时，在独立的 Python 环境中安装一个后端。Apple Silicon 可用 `mlx-whisper`，CPU 可用 `faster-whisper`。首次加载模型通常需要联网。安装包不含模型权重。

## 使用示例

把文件附到会话中，或将示例里的路径换成实际文件或已授权保存的分享页链接。

```text
$tencent-meeting-notes 处理这份讲座录屏 ./lecture.mp4。核对共享画面，保留 MP4，
生成中文逐字稿和 SRT 字幕。对照画面整理 Markdown 讲座笔记，
将课件提示词逐条放在代码块中，标注用途、回看时间和可见页码。
```

```text
$tencent-meeting-notes 使用已有的 transcript.md 和 lecture.mp4，
只整理讲座笔记和提示词。检查快速翻页时短暂出现的内容。
```

## 工作流程

| 环节 | 说明 |
| --- | --- |
| [获取录制](references/acquire.md) | 优先使用官方导出。遇到权限限制可改用已提供的本地文件。 |
| [媒体检查](scripts/media.py) | 核对时长和音视频轨，解码检查，抽取音频、概览图和指定时刻的原图。 |
| [转写](scripts/transcribe.py) | 识别音频或导入带时间码的 Markdown、SRT、Whisper JSON，检查重复、空档和末段时间。 |
| [整理笔记](references/notes.md) | Codex 对照转写和课件撰写笔记，区分课件原文、现场示范和整理者改写。 |

完整操作见 [SKILL.md](SKILL.md)。只处理有权保存和使用的录制。请在技能目录外保存媒体、临时链接、转写稿与生成的笔记，避免连同源码提交。
