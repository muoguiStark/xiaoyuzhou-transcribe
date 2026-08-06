"""单集查询与「标题 → 单集 URL」解析
用法:
  python3 episodes.py fetch --podcast <播客名> [--limit N] [--days N]
  python3 episodes.py resolve --podcast <播客名> --title "<标题>"

resolve 两级策略:
  ① __NEXT_DATA__ eid 匹配（精确 → 归一化模糊匹配）；多条候选 exit 2 列出请用户确认
  ② 都失败: 不猜 URL，exit 3 提示向用户要 App 单集分享链接
（注: feed.xyzfm.space/<pid> 返回 404，feed ID ≠ PID 且无公开映射，故无 RSS 兜底；
页面数据覆盖最近 ~15 集，超过范围的旧集直接走 ②）
"""
import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import episodes_from_next_data, extract_next_data, http_get, load_config, log, normalize


def get_podcast(cfg, name_or_url):
    """按名字/URL/PID 在关注清单里找播客。"""
    podcasts = json.load(open(cfg["podcasts_file"], encoding="utf-8")) if os.path.isfile(cfg["podcasts_file"]) else []
    t = (name_or_url or "").strip()
    for p in podcasts:
        if t in (p["name"], p["url"], p["pid"]):
            return p
    return None


def fmt_date(iso):
    """ISO 日期（2026-08-05T09:47:22.291Z）→ YYYY-MM-DD。"""
    m = re.match(r"(\d{4}-\d{2}-\d{2})", iso or "")
    return m.group(1) if m else ""


def fmt_duration(secs):
    """秒 → HH:MM:SS（不足一小时为 MM:SS）。"""
    secs = int(secs or 0)
    if secs <= 0:
        return "时长未知"
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


DESC_LIMIT = 300


def clean_desc(text):
    """简介压缩为单行，截断到 DESC_LIMIT 字符。"""
    t = " ".join((text or "").strip().split())
    return t[:DESC_LIMIT] + ("…" if len(t) > DESC_LIMIT else "")


def cmd_fetch(cfg, args):
    p = get_podcast(cfg, args.podcast)
    if not p:
        log(f"✗ 关注清单中未找到「{args.podcast}」，先添加播客（直接说播客名或贴主页链接）")
        return 1
    page = http_get(p["url"], cfg)
    eps = episodes_from_next_data(extract_next_data(page))
    if not eps:
        log("✗ 页面解析失败，未拿到单集列表（可能被反爬，稍后重试；或向用户要 App 分享链接）")
        return 1

    days = args.days
    if days:
        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
        keep = []
        for e in eps:
            try:
                dt = datetime.datetime.fromisoformat(e["pubDate"].replace("Z", "+00:00"))
                if dt >= cutoff:
                    keep.append(e)
            except ValueError:
                keep.append(e)  # 日期无法解析时保留
        eps = keep

    limit = args.limit or 15
    log(f"{p['name']} | 最近 {min(limit, len(eps))} 集")
    for i, e in enumerate(eps[:limit], 1):
        log(f"{i}. {e['title']} | {fmt_date(e['pubDate'])} | {fmt_duration(e['duration'])}")
        desc = clean_desc(e["description"])
        if desc:
            log(f"   {desc}")
        log(f"   https://www.xiaoyuzhoufm.com/episode/{e['eid']}")
    return 0


def resolve_from_next_data(cfg, p, target):
    """返回 (匹配列表[dict], 状态码)。状态: 0 唯一, 2 多候选。"""
    page = http_get(p["url"], cfg)
    eps = episodes_from_next_data(extract_next_data(page))
    t_norm = normalize(target)
    exact, fuzzy = [], []
    for e in eps:
        if e["title"] == target:
            exact.append(e)
        elif t_norm:
            e_norm = normalize(e["title"])
            # 归一化子串包含匹配（容忍缺集数前缀/标点差异），t_norm 过短不参与防误匹配
            if len(t_norm) >= 5 and (t_norm in e_norm or e_norm in t_norm):
                fuzzy.append(e)
    matched = exact or fuzzy
    if len(matched) == 1:
        return matched, 0
    return matched, 2


def cmd_resolve(cfg, args):
    p = get_podcast(cfg, args.podcast)
    if not p:
        log(f"✗ 关注清单中未找到「{args.podcast}」")
        return 1
    target = args.title.strip()

    # L1: __NEXT_DATA__ eid 匹配
    try:
        matched, status = resolve_from_next_data(cfg, p, target)
        if status == 0:
            url = f"https://www.xiaoyuzhoufm.com/episode/{matched[0]['eid']}"
            log(url)
            return 0
        if status == 2 and len(matched) >= 2:
            log(f"✗ 标题匹配到 {len(matched)} 条候选，请用户确认（或提供 App 单集分享链接）:")
            for m in matched:
                log(f"  {m['title']} | https://www.xiaoyuzhoufm.com/episode/{m['eid']}")
            return 2
    except Exception as e:
        log(f"（主页解析失败: {e}）")

    # L2: 不猜 URL
    log(f"✗ 无法解析「{target}」的单集链接（页面数据未命中；若该期不在最近 ~15 集内，属正常）。请向用户要该期的 App 单集分享链接（或提供完整标题）。")
    return 3


def main():
    parser = argparse.ArgumentParser(description="小宇宙单集查询与解析")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_fetch = sub.add_parser("fetch", help="列出最近单集")
    p_fetch.add_argument("--podcast", required=True)
    p_fetch.add_argument("--limit", type=int, default=None)
    p_fetch.add_argument("--days", type=int, default=None)
    p_res = sub.add_parser("resolve", help="标题 → 单集 URL")
    p_res.add_argument("--podcast", required=True)
    p_res.add_argument("--title", required=True)
    args = parser.parse_args()

    cfg = load_config()
    handler = {"fetch": cmd_fetch, "resolve": cmd_resolve}[args.cmd]
    sys.exit(handler(cfg, args))


if __name__ == "__main__":
    main()
