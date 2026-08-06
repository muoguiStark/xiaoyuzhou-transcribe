"""环境自检：逐项检查依赖与配置，输出 ✓/✗，退出码 0=全通过 1=有缺失。
用法: python3 selfcheck.py
"""
import os
import platform
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import SKILL_DIR, find_tool, load_config, log

CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append((name, ok, detail))
    mark = "✓" if ok else "✗"
    print(f"{mark} {name}" + (f" — {detail}" if detail else ""))


def install_hints():
    os_name = platform.system()
    print("\n安装提示：")
    if os_name == "Darwin":
        print("  uv:        curl -LsSf https://astral.sh/uv/install.sh | sh")
        print("  ffmpeg:    brew install ffmpeg")
        print("  xyz-dl:    uv tool install --from \"git+https://github.com/shiquda/xyz-dl.git\" xyz-dl")
    elif os_name == "Linux":
        print("  uv:        curl -LsSf https://astral.sh/uv/install.sh | sh")
        print("  ffmpeg:    sudo apt install ffmpeg   # 或发行版对应包管理器")
        print("  xyz-dl:    uv tool install --from \"git+https://github.com/shiquda/xyz-dl.git\" xyz-dl")
    elif os_name == "Windows":
        print("  uv:        powershell -c \"irm https://astral.sh/uv/install.ps1 | iex\"")
        print("  ffmpeg:    winget install Gyan.FFmpeg   # 装后确保 ffmpeg.exe 在 PATH")
        print("  xyz-dl:    uv tool install --from \"git+https://github.com/shiquda/xyz-dl.git\" xyz-dl")
    print("  若命令已安装但提示找不到，请确认其目录在 PATH 中（uv 默认装到 ~/.local/bin）")


def main():
    print(f"小宇宙播客转录 skill 自检（{SKILL_DIR}）\n")

    # Python 版本
    ver = sys.version_info
    check("python3", ver >= (3, 10), f"{ver.major}.{ver.minor}.{ver.micro}")

    # ffmpeg / ffprobe
    ffmpeg = find_tool("ffmpeg")
    ffprobe = find_tool("ffprobe")
    check("ffmpeg", bool(ffmpeg), ffmpeg or "未找到")
    check("ffprobe", bool(ffprobe), ffprobe or "未找到")

    # xyz-dl
    xyz = find_tool("xyz-dl")
    check("xyz-dl", bool(xyz), xyz or "未找到")

    # 配置
    try:
        cfg = load_config()
        check("config.json 可读", True)
    except Exception as e:
        check("config.json 可读", False, str(e))
        cfg = None

    if cfg is not None:
        # API key（只报是否设置，不打印值）
        key = os.environ.get("DASHSCOPE_API_KEY", "")
        check("DASHSCOPE_API_KEY", bool(key), "已设置" if key else "未设置（export DASHSCOPE_API_KEY=sk-...）")
        # base_url 占位检查
        base = cfg.get("dashscope_base_url", "")
        placeholder = "YOUR-WORKSPACE" in base or "YOUR_" in base
        check("DASHSCOPE_BASE_URL", bool(base) and not placeholder,
              base if base else "config.json 未配置 dashscope_base_url")
        # ASR 模型
        check("ASR 模型", bool(cfg.get("asr_model")), cfg.get("asr_model", "未配置"))
        # vault 目录
        vault = cfg.get("vault", "")
        check("vault 目录", os.path.isdir(vault), vault if os.path.isdir(vault) else f"不存在（跨机器部署可忽略）: {vault}")
        # workdir 可创建
        workdir = cfg.get("workdir", "")
        try:
            os.makedirs(workdir, exist_ok=True)
            check("workdir", True, workdir)
        except OSError as e:
            check("workdir", False, str(e))

    ok = all(ok_ for _, ok_, _ in CHECKS)
    if not ok:
        install_hints()
    print(f"\n结果: {'全部通过' if ok else '存在缺失，请先按提示补齐'}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
