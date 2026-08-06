"""清理某期的工作目录（音频 + 切段 + raw 转录），md 落库后调用。
用法:
  python3 cleanup.py <episode_workdir> [--yes]

安全: 目标路径必须位于 config 的 workdir 内（路径白名单，防误删）；不删除 podcasts.json。
"""
import argparse
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_config, log


def dir_size(path):
    total = 0
    for root, _, files in os.walk(path):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return total


def main():
    parser = argparse.ArgumentParser(description="清理某期的工作目录")
    parser.add_argument("target", help="要删除的目录（须位于 workdir 内）")
    parser.add_argument("--yes", action="store_true", help="免确认")
    args = parser.parse_args()

    cfg = load_config()
    workdir = os.path.realpath(cfg["workdir"])
    target = os.path.realpath(args.target)

    # 路径白名单
    if target == workdir:
        raise SystemExit("✗ 拒绝删除 workdir 根目录")
    if not target.startswith(workdir + os.sep):
        raise SystemExit(f"✗ 目标不在 workdir 内，拒绝删除: {target}")
    if not os.path.isdir(target):
        raise SystemExit(f"✗ 目录不存在: {target}")

    size_mb = dir_size(target) / 1024 / 1024
    log(f"将删除: {target}（{size_mb:.1f} MB）")
    if not args.yes:
        confirm = input("确认删除? [y/N] ").strip().lower()
        if confirm != "y":
            log("已取消")
            return 1

    shutil.rmtree(target)
    log(f"✓ 已删除。剩余 workdir 内容:")
    if os.path.isdir(workdir):
        for item in sorted(os.listdir(workdir)):
            p = os.path.join(workdir, item)
            log(f"  {item}/" if os.path.isdir(p) else f"  {item}")
    return 0


if __name__ == "__main__":
    main()
