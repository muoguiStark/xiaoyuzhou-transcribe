"""共享工具层：配置加载（config.json + 环境变量覆盖）、HTTP 抓取、工具定位。
仅使用 python3 标准库，零第三方依赖。跨平台（macOS / Linux / Windows）。
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 环境变量覆盖映射：env 名 -> config 键
ENV_OVERRIDES = {
    "XIAOYUZHOU_VAULT": "vault",
    "XIAOYUZHOU_WORKDIR": "workdir",
    "XIAOYUZHOU_PODCASTS_FILE": "podcasts_file",
    "XIAOYUZHOU_CHUNK_SECONDS": "chunk_seconds",
    "XIAOYUZHOU_ASR_MODEL": "asr_model",
    "DASHSCOPE_BASE_URL": "dashscope_base_url",
}


def load_config():
    """读取 skill 目录下的 config.json，应用环境变量覆盖（env > config），展开 ~ 路径。"""
    path = os.path.join(SKILL_DIR, "config.json")
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    for env_name, key in ENV_OVERRIDES.items():
        val = os.environ.get(env_name)
        if val:
            cfg[key] = val
    # 类型转换：chunk_seconds 环境变量可能是字符串
    if isinstance(cfg.get("chunk_seconds"), str):
        try:
            cfg["chunk_seconds"] = int(cfg["chunk_seconds"])
        except ValueError:
            pass
    for key in ("vault", "workdir", "podcasts_file"):
        if cfg.get(key):
            cfg[key] = os.path.expanduser(str(cfg[key]))
    if cfg.get("podcasts_file") is None:
        cfg["podcasts_file"] = os.path.join(cfg["workdir"], "podcasts.json")
    return cfg


def find_tool(name):
    """定位可执行文件：先 PATH（shutil.which），再回退 ~/.local/bin（uv 默认安装位置，常见 PATH 未包含场景）。"""
    found = shutil.which(name)
    if found:
        return found
    local = os.path.expanduser(os.path.join("~", ".local", "bin", name))
    if os.path.isfile(local) and os.access(local, os.X_OK):
        return local
    return None


def run_cmd(args, timeout=600, check=True):
    """执行外部命令，返回 CompletedProcess。list 形式传参，天然跨平台。"""
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=check)


def http_get(url, cfg, retries=None):
    """GET 页面文本：UA + 指数退避重试（403/429/5xx/网络错误），重试上限取 config。"""
    retries = retries if retries is not None else int(cfg.get("max_retries", 3))
    timeout = float(cfg.get("request_timeout", 60))
    ua = cfg.get("user_agent", "Mozilla/5.0")
    last_err = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "*/*"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (403, 429) or e.code >= 500:
                time.sleep(2 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"请求失败（{retries + 1} 次尝试）: {url} — {last_err}")


def http_post_json(url, payload, cfg, headers=None):
    """POST JSON 到 OpenAI 兼容端点，返回 (status, body_dict)。调用方负责错误处理。"""
    data = json.dumps(payload).encode("utf-8")
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers)
    timeout = float(cfg.get("request_timeout", 180))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(body)
        except json.JSONDecodeError:
            return e.code, {"error": {"message": body[:500]}}


def log(msg):
    print(msg, flush=True)


# ---------- 小宇宙页面解析 ----------

import html as html_lib
import re

NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
JSON_LD_RE = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.S)


def extract_next_data(html_text):
    """提取 __NEXT_DATA__ 的 JSON 对象，失败返回 None。"""
    m = NEXT_DATA_RE.search(html_text)
    if not m:
        return None
    try:
        return json.loads(html_lib.unescape(m.group(1)))
    except (json.JSONDecodeError, ValueError):
        return None


def extract_json_ld(html_text):
    """提取页面所有 application/ld+json 脚本的 JSON 对象列表（逐个容错）。"""
    out = []
    for m in JSON_LD_RE.finditer(html_text):
        try:
            out.append(json.loads(html_lib.unescape(m.group(1))))
        except (json.JSONDecodeError, ValueError):
            continue
    return out


def podcast_name_from_jsonld(json_ld_list):
    """从 JSON-LD 列表里找 podcast-show / PodcastSeries 节点的 name。"""
    for obj in json_ld_list:
        if not isinstance(obj, dict):
            continue
        types = obj.get("@type")
        types = [types] if isinstance(types, str) else types or []
        if any("podcast" in str(t).lower() or "series" in str(t).lower() for t in types):
            if obj.get("name"):
                return obj["name"]
    return None


def podcast_name_from_next_data(data):
    """在 __NEXT_DATA__ 中找 type=PODCAST 节点（字段为 pid + title，实测结构）。"""
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "PODCAST" and isinstance(node.get("pid"), str) and isinstance(node.get("title"), str):
                found.append(node["title"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(data)
    return found[0] if found else None


def episodes_from_next_data(data):
    """收集 __NEXT_DATA__ 中所有 type=EPISODE 节点（实测含 eid/title/description/pubDate/duration/enclosure）。
    按 eid 去重，保持出现顺序。"""
    found = {}

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "EPISODE" and isinstance(node.get("eid"), str) and isinstance(node.get("title"), str):
                found[node["eid"]] = {
                    "eid": node["eid"],
                    "title": node["title"],
                    "description": node.get("description", "") or "",
                    "pubDate": node.get("pubDate", "") or "",
                    "duration": node.get("duration", 0) or 0,
                    "enclosure": node.get("enclosure", "") or "",
                }
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(data)
    return list(found.values())


def fetch_podcast_name(url, cfg):
    """抓播客主页并解析播客名（__NEXT_DATA__ 的 PODCAST 节点，实测结构；JSON-LD 已不存在于页面）。"""
    page = http_get(url, cfg)
    name = podcast_name_from_next_data(extract_next_data(page))
    if not name:
        name = podcast_name_from_jsonld(extract_json_ld(page))
    return name


def normalize(s):
    """标题/名字归一化：全角→半角、去空白、去标点，用于模糊匹配。"""
    out = []
    for ch in s or "":
        code = ord(ch)
        if code == 0x3000:
            ch = " "
        elif 0xFF01 <= code <= 0xFF5E:
            ch = chr(code - 0xFEE0)
        if ch.isalnum() or ("一" <= ch <= "鿿") or ch.isascii() and ch.isalnum():
            out.append(ch)
    return "".join(out).lower()
