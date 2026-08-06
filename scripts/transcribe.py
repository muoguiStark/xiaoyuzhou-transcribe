"""转录管线: 下载（xyz-dl）→ ffprobe 时长 → ffmpeg 切段 → 逐段 ASR → 拼接 raw 转录文本
用法:
  python3 transcribe.py --url <单集URL> [--workdir <目录>] [--max-segments N] [--audio <本地音频>]

产物: <workdir>/<播客名>/<标题>_raw.txt（纯文本，无说话人标记，供 AI agent 做说话人标注）
依赖环境变量: DASHSCOPE_API_KEY；ASR 模型取 config 的 asr_model（可被 XIAOYUZHOU_ASR_MODEL 覆盖）
"""
import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import find_tool, http_post_json, load_config, log


def probe_duration(ffprobe, audio):
    """返回秒数（float）和 HH:MM:SS 字符串。"""
    out = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration",
                          "-of", "json", audio], capture_output=True, text=True)
    secs = float(json.loads(out.stdout)["format"]["duration"])
    h, rem = divmod(int(secs), 3600)
    m, s = divmod(rem, 60)
    return secs, f"{h:02d}:{m:02d}:{s:02d}"


def find_audio_dir(workdir):
    """xyz-dl 输出后，递归找音频文件，返回 (音频路径, 播客名)。取体积最大者。"""
    exts = {".mp3", ".m4a", ".wav", ".aac", ".flac"}
    best, best_size = None, -1
    for root, _, files in os.walk(workdir):
        for fn in files:
            if os.path.splitext(fn)[1].lower() in exts:
                path = os.path.join(root, fn)
                size = os.path.getsize(path)
                if size > best_size:
                    best, best_size = path, size
    if not best:
        raise RuntimeError(f"未在 {workdir} 下找到音频文件")
    podcast_dir = os.path.dirname(best)
    podcast_name = os.path.basename(podcast_dir) or "podcast"
    return best, podcast_name


def segment(ffmpeg, audio, out_dir, chunk_sec):
    os.makedirs(out_dir, exist_ok=True)
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", audio,
                    "-f", "segment", "-segment_time", str(chunk_sec),
                    "-c:a", "libmp3lame", "-q:a", "4", "-ar", "44100", "-ac", "1",
                    os.path.join(out_dir, "seg_%03d.mp3")], check=True)
    segs = sorted(f for f in os.listdir(out_dir) if f.startswith("seg_") and f.endswith(".mp3"))
    return [os.path.join(out_dir, s) for s in segs]


def asr_segment(seg_path, cfg, segment_no, total):
    """调百炼 OpenAI 兼容 chat/completions，返回该段转写文本。重试 429/5xx/网络错误。"""
    key = os.environ.get("DASHSCOPE_API_KEY", "")
    if not key:
        raise RuntimeError("未设置 DASHSCOPE_API_KEY 环境变量")
    with open(seg_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    url = cfg["dashscope_base_url"].rstrip("/") + "/chat/completions"
    payload = {
        "model": cfg["asr_model"],
        "messages": [{"role": "user", "content": [
            {"type": "input_audio", "input_audio": {"data": f"data:audio/mp3;base64,{b64}"}}]}],
        "stream": False,
    }
    retries = int(cfg.get("max_retries", 3))
    for attempt in range(retries + 1):
        status, body = http_post_json(url, payload, cfg, headers={"Authorization": f"Bearer {key}"})
        if status == 200:
            return body["choices"][0]["message"]["content"].strip()
        err_msg = (body.get("error") or {}).get("message", "") if isinstance(body, dict) else ""
        if "audio is too long" in err_msg:
            raise RuntimeError("音频段超长（audio is too long）：请调小 config 的 chunk_seconds 后重试")
        if status in (429,) or status >= 500:
            wait = 5 * (attempt + 1)
            log(f"  第 {segment_no}/{total} 段 HTTP {status}，{wait}s 后重试（{attempt + 1}/{retries + 1}）")
            time.sleep(wait)
            continue
        raise RuntimeError(f"第 {segment_no} 段 ASR 失败 HTTP {status}: {err_msg or body}")
    raise RuntimeError(f"第 {segment_no} 段 ASR 重试耗尽")


def safe_filename(title):
    """文件名安全化（Windows 非法字符替换），用于 raw 文件名。"""
    for ch in '\\/:*?"<>|':
        title = title.replace(ch, "-")
    return title


def main():
    parser = argparse.ArgumentParser(description="小宇宙单集转录管线")
    parser.add_argument("--url", default=None, help="小宇宙单集 URL")
    parser.add_argument("--workdir", default=None, help="工作目录（默认 config 的 workdir）")
    parser.add_argument("--max-segments", type=int, default=None, help="最多转写前 N 段（低成本验证用）")
    parser.add_argument("--audio", default=None, help="跳过下载，直接用本地音频文件")
    parser.add_argument("--no-xyzdl", action="store_true", help="跳过下载步骤（需 --audio）")
    args = parser.parse_args()

    cfg = load_config()
    workdir = os.path.expanduser(args.workdir) if args.workdir else cfg["workdir"]
    os.makedirs(workdir, exist_ok=True)

    # 1. 下载
    audio = args.audio
    if not audio:
        if args.no_xyzdl:
            raise SystemExit("--no-xyzdl 需要配合 --audio")
        if not args.url:
            raise SystemExit("需要 --url 或 --audio")
        xyz = find_tool("xyz-dl")
        if not xyz:
            raise SystemExit("未找到 xyz-dl，请先安装: uv tool install --from \"git+https://github.com/shiquda/xyz-dl.git\" xyz-dl")
        log(f"下载中: {args.url}")
        dl_dir = os.path.join(workdir, "download")
        os.makedirs(dl_dir, exist_ok=True)
        subprocess.run([xyz, args.url, "--output", dl_dir], check=True)
        audio, _ = find_audio_dir(dl_dir)
    log(f"音频: {audio}")

    # 2. 时长
    ffprobe = find_tool("ffprobe")
    if not ffprobe:
        raise SystemExit("未找到 ffprobe，请安装 ffmpeg")
    secs, dur_str = probe_duration(ffprobe, audio)
    log(f"时长: {dur_str}")

    # 3. 切段
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        raise SystemExit("未找到 ffmpeg，请安装")
    seg_dir = os.path.join(workdir, "segments")
    chunk_sec = int(cfg.get("chunk_seconds", 120))
    segs = segment(ffmpeg, audio, seg_dir, chunk_sec)
    if args.max_segments:
        segs = segs[: args.max_segments]
    log(f"切段: {len(segs)} 段 × {chunk_sec}s")

    # 4. 逐段 ASR
    parts = []
    for i, seg in enumerate(segs, 1):
        log(f"[{i}/{len(segs)}] {os.path.basename(seg)}")
        parts.append(asr_segment(seg, cfg, i, len(segs)))

    # 5. 拼接落盘
    raw = os.path.join(workdir, f"{safe_filename(os.path.splitext(os.path.basename(audio))[0])}_raw.txt")
    with open(raw, "w", encoding="utf-8") as f:
        f.write("\n\n".join(parts))
    total_chars = sum(len(p) for p in parts)
    log(f"完成: {raw}（{total_chars} 字符, {len(parts)} 段）")
    log(f"时长 {dur_str} | 模型 {cfg['asr_model']} | 下一步由 AI agent 做说话人标注")


if __name__ == "__main__":
    main()
