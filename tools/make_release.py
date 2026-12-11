# -*- coding: utf-8 -*-
"""GitHub Release 创建 + 资产上传（token 取自 .git-credentials，绝不回显）。"""
import io
import json
import sys
import urllib.request

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                              errors="replace")

REPO = "yimeng2026/score-universal-ir"
TAG = "v1.0.0-seven-works"
ASSET = r"D:\score-universal-ir\artifacts\release-v1.zip"

cred = ""
for line in open(r"C:\Users\一梦\.git-credentials", encoding="utf-8"):
    if "github.com" in line:
        cred = line.strip()
        break
token = cred.replace("https://", "").split("@")[0].split(":", 1)[1]
assert token, "no token"

BODY = """## 八部全原创管弦乐作品（母带 FLAC + MIDI + report）

| 编号 | 作品 | 规模 | 生长指数(v3 三面: 表型/内容/组织) |
|---|---|---|---|
| V0 | 战无不胜 v7.2 | 1600 小节 4 乐章 | 0.349 / 0.359 / 0.136 |
| A | 山河四季 | 1640 小节 4 乐章 | 0.427 / 0.292 / 0.167 |
| B | 丝路行 | 1500 小节 5 乐章 | 0.447 / 0.368 / 0.136 |
| C | 节气八阕 | 1440 小节 8 阕 | 0.342 / 0.137 / 0.105 |
| D | 岳（协奏曲） | 620 小节 单乐章 | — / — / — |
| E | 编钟·华夏 | 700 小节 2 乐章 | 0.189 / 0.498 / 0.306 |
| F | 大河 | 620 小节 单乐章 | — / — / — |
| VII | 承 | 1800 小节 5 节 | 0.354 / 0.197 / 0.074 |
| VIII | 衍（恰空） | 820 小节 单乐章 | — / — / — |
| IX | 回（赋格） | 750 小节 单乐章 | — / — / — |
| X | 点（音色旋律） | 490 小节 单乐章 | — / — / — |
| XI | 衡（拱形对称） | 580 小节 单乐章 | — / — / — |
| XII | 流（相位极简） | 600 小节 单乐章 | — / — / — |

全部由 score-universal-ir 生成管线作曲（五声语法 + 判据驱动），无任何现有旋律输入。
范式转换论证见 PARADIGM-OF-NATURAL-GROWTH.md。
母带 v2（外部评审 P1 采纳）：全辑统一响度基准 -16 LUFS（实测 -16.0~-17.7，
旧版散布 -15~-22.8 / 落差 7.8 LU 的 limiter 线性归一 bug 已修复），TP ≤ -1.5 dBTP，
无总线压缩，LRA 全部保持。含八部全总谱 PDF。
诚实边界：MuseScore 音源渲染（非真乐团），力度弧经母带层补偿。
"""


def api(url, method="GET", data=None, ctype="application/json"):
    import time
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(
                url, method=method,
                headers={"Authorization": f"Bearer {token}",
                         "Accept": "application/vnd.github+json"})
            if data is not None:
                req.add_header("Content-Type", ctype)
                req.data = data if isinstance(data, bytes) else \
                    json.dumps(data).encode()
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError:
            raise
        except Exception as e:                      # 网络 10060 抖动重试
            last = e
            print(f"  net retry {attempt + 1}: {e}")
            time.sleep(5 * (attempt + 1))
    raise last


# 已存在则复用；不存在（404）则创建
try:
    rels = api(f"https://api.github.com/repos/{REPO}/releases/tags/{TAG}")
    rel = rels[0] if isinstance(rels, list) and rels else rels
except urllib.error.HTTPError as e:
    if e.code == 404:
        rel = {}
    else:
        raise

if not rel.get("id"):
    rel = api(f"https://api.github.com/repos/{REPO}/releases", "POST", {
        "tag_name": TAG, "target_commitish": "main",
        "name": "自然生长的正统 · 八部作品 v1.0",
        "body": BODY, "draft": False, "prerelease": False})
    print("created:", rel["html_url"])
else:
    # 已存在的 release：正文与最新读数同步（PATCH 只动 name/body）
    api(f"https://api.github.com/repos/{REPO}/releases/{rel['id']}", "PATCH",
        {"name": "自然生长的正统 · 八部作品 v1.0", "body": BODY})
    print("existing release body updated:", rel["html_url"])

# 刷新语义：旧资产存在则删除（GitHub 不支持原位覆盖），然后始终重传
old = next((a for a in rel.get("assets", [])
            if a["name"] == "seven-works-v1.0.zip"), None)
if old is not None:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/releases/assets/{old['id']}",
        method="DELETE",
        headers={"Authorization": f"Bearer {token}",
                 "Accept": "application/vnd.github+json"})
    urllib.request.urlopen(req, timeout=120)
    print("old asset deleted")

data = open(ASSET, "rb").read()
print(f"uploading {len(data)/1e6:.0f} MB ...")
import time
for attempt in range(4):
    try:
        req = urllib.request.Request(
            f"https://uploads.github.com/repos/{REPO}/releases/{rel['id']}/assets"
            f"?name=seven-works-v1.0.zip", method="POST", data=data,
            headers={"Authorization": f"Bearer {token}",
                     "Content-Type": "application/zip",
                     "Content-Length": str(len(data))})
        with urllib.request.urlopen(req, timeout=3600) as r:
            a = json.loads(r.read())
        print("asset:", a["name"], a["size"], "state:", a["state"])
        break
    except Exception as e:
        print(f"  upload retry {attempt + 1}: {e}")
        time.sleep(10 * (attempt + 1))

print("DONE", rel["html_url"])
