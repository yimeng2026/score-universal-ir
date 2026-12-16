# -*- coding: utf-8 -*-
"""源审计：逐个抓 robots.txt、做 robots 判定、探测最小公开端点，落证据。

产出
----
- reviews/audit/source_audit.json       汇总（提交进 git，体积小）
- reviews/audit/robots/<source-id>.txt  抓到的 robots 原文快照（公开文件，提交）

服务条款/许可证的**法律文本核实**是人工 + WebSearch/WebFetch 完成后写入
reviews/sources.json 的（含 checked_at 与 evidence URL）；本脚本只负责可复现的
机器证据：robots 状态、代表性路径的 can_fetch、无鉴权端点的状态码。

用法：
    .venv/bin/python -m tools.reviews.audit_sources
    .venv/bin/python tools/reviews/audit_sources.py --offline   # 只用已有快照重算
"""
from __future__ import annotations

import argparse
import io
import sys
import urllib.robotparser
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .common import (
    AUDIT_JSON, ROBOTS_SNAPSHOT_DIR, USER_AGENT, ensure_dirs,
    load_sources, now_iso, sha256_text, write_json,
)

# 每个源选一个有代表性的路径验证 robots 口径（只做判定，不实际抓取该路径）。
ROBOT_TEST_PATHS: dict[str, list[str]] = {
    "wikipedia-zh": ["/w/api.php", "/wiki/%E8%8C%83%E7%89%B9%E8%A5%BF"],
    "wikipedia-en": ["/w/api.php", "/wiki/OK_Computer"],
    "musiccaps": ["/datasets/googleai/musiccaps"],
    "kaggle-platform": ["/datasets/googleai/musiccaps"],
    "mtg-jamendo": ["/records/3826813", "/api/records/3826813/files"],
    "lastfm": ["/2.0/"],
    "musicbrainz": ["/ws/2/release/?query=ok+computer", "/release/"],
    "jamendo-api": ["/v3.0/tracks/"],
    "douban-music": ["/review/1234567/", "/subject/1234567/", "/search?search_text=x"],
    "netease-cloud-music": ["/song?id=1", "/api/v1/resource/comments/R_SO_4_1"],
    "qq-music": ["/n/ryqq_v2/search", "/n/ryqq_v2/playlist/1"],
    "song-describer": ["/records/10072001"],
    "lp-musiccaps": ["/datasets/seungheondoh/LP-MusicCaps-MC"],
}

# 无鉴权最小探测：只记录状态码/内容类型/短摘要，不抓取业务数据。
ENDPOINT_PROBES: dict[str, list[str]] = {
    "lastfm": ["https://ws.audioscrobbler.com/2.0/?method=track.getInfo&api_key=&format=json"],
    "jamendo-api": ["https://api.jamendo.com/v3.0/tracks/?format=json"],
    "musicbrainz": ["https://musicbrainz.org/ws/2/release/?query=okcomputer&fmt=json&limit=1"],
    "douban-music": ["https://music.douban.com/"],
    "netease-cloud-music": ["https://music.163.com/"],
    "qq-music": ["https://y.qq.com/"],
}


def evaluate_robots(robots_text: str, paths: list[str]) -> dict[str, Any]:
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(robots_text.splitlines())
    out: dict[str, Any] = {}
    for p in paths:
        out[p] = {
            "score_pilot_ua": rp.can_fetch(USER_AGENT, p),
            "wildcard_ua": rp.can_fetch("*", p),
        }
    crawl_delay = rp.crawl_delay("*")
    return {"can_fetch": out, "crawl_delay_wildcard": crawl_delay}


def fetch_robots(url: str, session) -> dict[str, Any]:
    try:
        resp = session.get(url, timeout=25)
        text = resp.text if resp.status_code == 200 else ""
        return {
            "url": url,
            "status": resp.status_code,
            "final_url": str(resp.url),
            "content_type": resp.headers.get("Content-Type", ""),
            "bytes": len(resp.content),
            "sha256": sha256_text(text) if text else None,
            "text": text,
            "error": None,
        }
    except Exception as e:  # 网络阻断/超时不应中断整个审计
        return {"url": url, "status": None, "text": "", "error": f"{type(e).__name__}: {e}"}


def probe_endpoint(url: str, session) -> dict[str, Any]:
    try:
        resp = session.get(url, timeout=20)
        body = resp.text[:240].replace("\n", " ")
        return {
            "url": url, "status": resp.status_code,
            "content_type": resp.headers.get("Content-Type", ""),
            "bytes": len(resp.content), "snippet": body, "error": None,
        }
    except Exception as e:
        return {"url": url, "status": None, "error": f"{type(e).__name__}: {e}"}


def run(offline: bool = False) -> int:
    ensure_dirs()
    registry = load_sources()
    entries: list[dict[str, Any]] = []
    session = None
    if not offline:
        try:
            from .common import make_session
            session = make_session()
        except SystemExit:
            raise
        except Exception:
            session = None

    for src in registry["sources"]:
        sid = src["id"]
        entry: dict[str, Any] = {
            "id": sid,
            "decision": src["decision"],
            "included_in_pilot": src["included_in_pilot"],
            "audited_at": now_iso(),
            "robots": None,
            "robots_evaluation": None,
            "endpoint_probes": [],
        }
        robots_url = src.get("urls", {}).get("robots")
        snapshot_path = ROBOTS_SNAPSHOT_DIR / f"{sid}.txt"

        if offline or session is None:
            if snapshot_path.exists():
                text = snapshot_path.read_text(encoding="utf-8", errors="replace")
                entry["robots"] = {"url": robots_url, "status": "snapshot",
                                   "sha256": sha256_text(text)}
                entry["robots_evaluation"] = evaluate_robots(
                    text, ROBOT_TEST_PATHS.get(sid, ["/"]))
            else:
                entry["robots"] = {"url": robots_url, "status": "missing-snapshot"}
        else:
            if robots_url:
                r = fetch_robots(robots_url, session)
                text = r.pop("text")
                entry["robots"] = r
                if text:
                    snapshot_path.write_text(text, encoding="utf-8")
                    entry["robots_evaluation"] = evaluate_robots(
                        text, ROBOT_TEST_PATHS.get(sid, ["/"]))
            for purl in ENDPOINT_PROBES.get(sid, []):
                entry["endpoint_probes"].append(probe_endpoint(purl, session))

        entries.append(entry)
        flag = "IN " if src["included_in_pilot"] else "OUT"
        status = (entry["robots"] or {}).get("status")
        print(f"[{flag}] {sid:22s} robots={status}  decision={src['decision']}")

    report = {
        "generated_at": now_iso(),
        "user_agent": USER_AGENT,
        "note": "本文件由 tools/reviews/audit_sources.py 生成；法律/许可结论以 reviews/sources.json 中人工核实的 evidence URL 为准。",
        "entries": entries,
    }
    write_json(AUDIT_JSON, report)
    print(f"\n→ {AUDIT_JSON.relative_to(Path.cwd()) if AUDIT_JSON.is_relative_to(Path.cwd()) else AUDIT_JSON}")
    print(f"→ robots 快照目录 {ROBOTS_SNAPSHOT_DIR}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--offline", action="store_true", help="不发网络请求，只用已有 robots 快照重算判定")
    args = ap.parse_args(argv)
    return run(offline=args.offline)


if __name__ == "__main__":
    raise SystemExit(main())
