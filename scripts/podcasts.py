"""关注播客清单管理：add / verify-name / list / remove
用法:
  python3 podcasts.py add <主页URL> [--name 覆盖名]
  python3 podcasts.py verify-name <期望名> <主页URL>
  python3 podcasts.py list
  python3 podcasts.py remove <播客名或URL>

说明: 「播客名 → URL」的搜索由 agent 的 WebSearch 工具完成（小宇宙搜索页对爬虫 404）。
URL 格式: https://www.xiaoyuzhoufm.com/podcast/<24位hex PID>
"""
import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import fetch_podcast_name, load_config, log, normalize

PID_RE = re.compile(r"^(?:https?://)?(?:www\.)?xiaoyuzhoufm\.com/podcast/([0-9a-fA-F]{24})/?$")


def parse_pid(url):
    m = PID_RE.match(url.strip())
    return m.group(1).lower() if m else None


def load_podcasts(path):
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []


def save_podcasts(path, podcasts):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(podcasts, f, ensure_ascii=False, indent=2)


def find_by_url(podcasts, url):
    for p in podcasts:
        if p.get("url") == url:
            return p
    return None


def cmd_add(cfg, args):
    pid = parse_pid(args.url)
    if not pid:
        log(f"✗ 无法从 URL 解析 PID，需形如 xiaoyuzhoufm.com/podcast/<24位hex>: {args.url}")
        return 1
    url = f"https://www.xiaoyuzhoufm.com/podcast/{pid}"

    name = args.name
    if not name:
        log(f"抓取播客主页解析播客名: {url}")
        name = fetch_podcast_name(url, cfg)
        if not name:
            log("✗ 页面解析失败，无法获取播客名。可用 --name 手动指定，或稍后重试。")
            return 1
    log(f"播客名: {name}")

    podcasts = load_podcasts(cfg["podcasts_file"])
    existing = find_by_url(podcasts, url)
    if existing:
        log(f"已在关注列表: {existing['name']}（{url}）")
        return 0
    entry = {
        "name": name,
        "pid": pid,
        "url": url,
        "added_at": datetime.date.today().isoformat(),
    }
    podcasts.append(entry)
    save_podcasts(cfg["podcasts_file"], podcasts)
    log(f"✓ 已添加: {name} → {url}")
    return 0


def cmd_verify_name(cfg, args):
    """agent 搜索到候选 URL 后，验证页面真实播客名是否与期望名一致。"""
    page_name = fetch_podcast_name(args.url, cfg)
    if not page_name:
        log(f"✗ 无法解析该主页的播客名: {args.url}")
        return 1
    if normalize(page_name) == normalize(args.name):
        log(f"✓ 匹配: {page_name}")
        return 0
    log(f"✗ 不匹配: 期望「{args.name}」，页面真实名「{page_name}」")
    return 1


def cmd_list(cfg, _args):
    podcasts = load_podcasts(cfg["podcasts_file"])
    if not podcasts:
        log("（关注列表为空。添加: 直接说播客名，或提供主页链接）")
        return 0
    for p in podcasts:
        log(f"{p['name']} | {p['pid']} | {p['url']}")
    return 0


def cmd_remove(cfg, args):
    podcasts = load_podcasts(cfg["podcasts_file"])
    target = args.target.strip()
    keep, removed = [], []
    for p in podcasts:
        if p["name"] == target or p["url"] == target or p["pid"] == target:
            removed.append(p)
        else:
            keep.append(p)
    if not removed:
        log(f"✗ 未找到: {target}")
        return 1
    save_podcasts(cfg["podcasts_file"], keep)
    for p in removed:
        log(f"✓ 已移除: {p['name']}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="小宇宙关注播客清单管理")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_add = sub.add_parser("add", help="添加播客（主页 URL，可用 --name 覆盖播客名）")
    p_add.add_argument("url")
    p_add.add_argument("--name", default=None)
    p_verify = sub.add_parser("verify-name", help="验证主页真实播客名与期望名一致")
    p_verify.add_argument("name")
    p_verify.add_argument("url")
    sub.add_parser("list", help="列出关注播客")
    p_rm = sub.add_parser("remove", help="移除播客（名字/URL/PID）")
    p_rm.add_argument("target")
    args = parser.parse_args()

    cfg = load_config()
    handler = {"add": cmd_add, "verify-name": cmd_verify_name, "list": cmd_list, "remove": cmd_remove}[args.cmd]
    sys.exit(handler(cfg, args))


if __name__ == "__main__":
    main()
