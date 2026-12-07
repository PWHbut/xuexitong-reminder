"""命令行入口：check（巡检）/ board（看板）/ status（状态）/ demo（离线演示）。"""
from __future__ import annotations

import json
import os
from datetime import datetime

from . import engine
from .config import Config


def _load_json(path: str, default):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return default


def _save_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)


def _decode_snapshot(raw: dict) -> dict[str, dict]:
    items = {}
    for key, it in raw.get("items", {}).items():
        it = dict(it)
        if it.get("deadline"):
            it["deadline"] = datetime.fromisoformat(it["deadline"])
        items[key] = it
    return items


def _encode_snapshot(items: dict[str, dict]) -> dict:
    out = {}
    for key, it in items.items():
        it = dict(it)
        if isinstance(it.get("deadline"), datetime):
            it["deadline"] = it["deadline"].isoformat()
        out[key] = it
    return {"taken_at": datetime.now().isoformat(), "items": out}


def run_check(cfg: Config, dry_run: bool = False) -> int:
    from .client import ChaoxingClient, SessionExpired
    from .notify import build_channels, dispatch

    snap_path = os.path.join(cfg.data_dir, "snapshot.json")
    state_path = os.path.join(cfg.data_dir, "state.json")
    prev = _decode_snapshot(_load_json(snap_path, {"items": {}}))
    state = _load_json(state_path, {})

    client = ChaoxingClient(cfg.cookie, cfg.throttle_seconds)
    try:
        curr = client.fetch_all()
    except SessionExpired:
        print("❌ 学习通登录已过期：请重新扫码登录并更新会话 Cookie 后再运行。")
        return 2

    now = datetime.now()
    events = engine.evaluate(prev, curr, state, now,
                             quiet=(cfg.quiet_start, cfg.quiet_end,
                                    cfg.quiet_end_minute))
    print(engine.render_board(curr, now))
    if events:
        print(f"\n本次产生 {len(events)} 条提醒：")
        if dry_run:
            for ev in events:
                print(f"- [{ev.level}] {ev.title}｜{ev.body}")
        else:
            stats = dispatch(events, build_channels(cfg))
            print(f"发送结果：{stats}")
    else:
        print("\n本次没有需要发送的提醒。")

    if not dry_run:
        _save_json(snap_path, _encode_snapshot(curr))
        _save_json(state_path, state)
    return 0


def run_board(cfg: Config) -> int:
    snap_path = os.path.join(cfg.data_dir, "snapshot.json")
    items = _decode_snapshot(_load_json(snap_path, {"items": {}}))
    if not items:
        print("还没有巡检快照，先运行一次 python run.py check")
        return 0
    print(engine.render_board(items, datetime.now()))
    return 0


def run_webboard(cfg: Config, out: str = "docs/index.html") -> int:
    """联网巡检一次并把综合看板网页写到 out（供 GitHub Pages 发布）。

    每门课只进入一次，作业与扩展板块（考试/通知/成绩/章节/讨论/资料）
    共享同一次进入拿到的参数；扩展板块均为 best-effort，失败自动降级。
    """
    from .board_html import render_board_html
    from .client import ChaoxingClient, SessionExpired

    client = ChaoxingClient(cfg.cookie, cfg.throttle_seconds)
    try:
        curr, extras = client.fetch_all_bundles()
    except SessionExpired:
        print("❌ 学习通登录已过期：请重新扫码登录并更新会话 Cookie 后再运行。")
        return 2
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(render_board_html(curr, datetime.now(), extras))
    print(f"看板已生成：{out}（共 {len(curr)} 项作业、{len(extras)} 门课扩展数据）")
    return 0


def run_status(cfg: Config, probe: bool = False) -> int:
    print(cfg.masked_summary())
    if probe:
        from .client import ChaoxingClient
        ok = ChaoxingClient(cfg.cookie, cfg.throttle_seconds).probe()
        print("会话探测:", "✅ 有效" if ok else "❌ 已失效，请重新扫码登录")
        return 0 if ok else 2
    return 0


def run_demo() -> int:
    """离线演示：用内置样例数据跑两轮巡检，展示提醒引擎效果（不联网）。"""
    now = datetime(2026, 12, 7, 15, 0)
    base = {
        "c1|等厚干涉": {"key": "c1|等厚干涉", "course": "大学物理（一）-2",
                      "title": "等厚干涉", "status": "未交",
                      "deadline": datetime(2026, 12, 7, 18, 0)},
        "c2|弯曲内力作业": {"key": "c2|弯曲内力作业", "course": "工程力学",
                        "title": "弯曲内力作业", "status": "待批阅",
                        "deadline": datetime(2026, 12, 6, 19, 0), "score": None},
        "c3|程序设计作业5": {"key": "c3|程序设计作业5", "course": "C语言程序设计",
                         "title": "程序设计作业5", "status": "未交",
                         "deadline": datetime(2026, 12, 10, 23, 59)},
    }
    state: dict = {}
    print("—— 第一轮（15:00）：建立快照 + 首次提醒 ——")
    for ev in engine.evaluate({}, base, state, now):
        print(f"[{ev.level}] {ev.title}｜{ev.body}")
    print(engine.render_board(base, now))

    later = datetime(2026, 12, 7, 17, 30)
    base2 = dict(base)
    base2["c2|弯曲内力作业"] = {**base["c2|弯曲内力作业"],
                             "status": "已完成", "score": 92, "max_score": 100}
    print("\n—— 第二轮（17:30）：等厚干涉进入4小时升级段 + 力学作业出分 ——")
    for ev in engine.evaluate(base, base2, state, later):
        print(f"[{ev.level}] {ev.title}｜{ev.body}")
    print("\n（同一阶段不会重复提醒：第一轮已提醒过的 mention 阶段在第二轮不会再出现。）")
    return 0
