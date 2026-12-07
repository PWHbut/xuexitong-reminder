"""提醒引擎：纯逻辑，可离线测试。

输入：上一次快照、本次快照、提醒状态、当前时间。
输出：要发送的提醒事件列表，并更新提醒状态（同一作业同一阶段只提醒一次）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

# 作业状态（与学习通页面文案对应）
STATUS_UNSUBMITTED = "未交"
STATUS_PENDING = "待批阅"
STATUS_DONE = "已完成"

HIGH_KEYWORDS = ("作业", "实验", "报告", "考试", "测验", "HW")

# DDL 阶段：从弱到强
STAGES = ["mention", "remind", "escalate", "urgent", "overdue"]
STAGE_LEVEL = {
    "mention": "normal",    # ≤3 天
    "remind": "normal",     # ≤1 天
    "escalate": "strong",   # ≤4 小时
    "urgent": "strong",     # ≤1 小时
    "overdue": "strong",    # 已过期（只提醒一次）
}
STAGE_TITLE = {
    "mention": "作业将在 3 天内截止",
    "remind": "⏰ 作业明天前截止",
    "escalate": "🚨 作业只剩不到 4 小时",
    "urgent": "🚨🚨 作业只剩不到 1 小时",
    "overdue": "⚠️ 作业已过期未交",
}


@dataclass
class Event:
    kind: str            # ddl / new / graded / returned
    level: str           # normal / strong
    title: str
    body: str
    key: str = ""


def item_key(item: dict) -> str:
    return item.get("key") or f"{item.get('course','')}|{item.get('title','')}"


def stage_for(deadline: datetime, now: datetime) -> str | None:
    delta = deadline - now
    if delta.total_seconds() < 0:
        return "overdue"
    if delta <= timedelta(hours=1):
        return "urgent"
    if delta <= timedelta(hours=4):
        return "escalate"
    if delta <= timedelta(days=1):
        return "remind"
    if delta <= timedelta(days=3):
        return "mention"
    return None


def in_quiet_hours(now: datetime, start_h: int, end_h: int, end_m: int) -> bool:
    t = now.hour * 60 + now.minute
    start = start_h * 60
    end = end_h * 60 + end_m
    if start > end:  # 跨午夜，如 23:00 - 07:30
        return t >= start or t < end
    return start <= t < end


def _fmt_deadline(dt: datetime) -> str:
    return dt.strftime("%m月%d日 %H:%M")


def evaluate(prev: dict[str, dict], curr: dict[str, dict],
             state: dict, now: datetime,
             quiet: tuple[int, int, int] = (23, 7, 30)) -> list[Event]:
    """prev/curr: key -> 作业 dict（含 course/title/status/deadline/score）。
    state 会被原地更新：{key: {"stages": [...], "status": str}}。
    免打扰时段内 normal 级事件不发送也不记阶段，等下轮巡检再发。
    """
    events: list[Event] = []
    quiet_now = in_quiet_hours(now, *quiet)
    first_run = not prev  # 没有旧快照时不报“新作业”，避免首次轰炸

    for key, item in curr.items():
        st = state.setdefault(key, {"stages": [], "status": item.get("status")})
        old = prev.get(key)
        status = item.get("status")

        # —— 事件型提醒 ——
        if old is not None:
            old_status = old.get("status")
            if old_status in (STATUS_PENDING, STATUS_DONE) and status == STATUS_UNSUBMITTED:
                events.append(Event(
                    kind="returned", level="strong",
                    title="⚠️ 作业被打回，需重新提交",
                    body=f"{item.get('course')}《{item.get('title')}》状态变回未交，请尽快检查。",
                    key=key))
            elif old_status == STATUS_PENDING and status == STATUS_DONE:
                score = item.get("score")
                body = f"{item.get('course')}《{item.get('title')}》已出分"
                if score is not None:
                    body += f"：{score}"
                    if item.get("max_score"):
                        body += f" / {item['max_score']}"
                body += "。"
                events.append(Event(kind="graded", level="normal",
                                    title="作业已批阅出分", body=body, key=key))
        elif not first_run and status == STATUS_UNSUBMITTED:
            high = any(k in (item.get("title") or "") for k in HIGH_KEYWORDS)
            events.append(Event(
                kind="new", level="normal",
                title="🆕 新作业发布" + ("（重点）" if high else ""),
                body=f"{item.get('course')}《{item.get('title')}》"
                     + (f"，截止 {_fmt_deadline(item['deadline'])}。" if item.get("deadline") else "。"),
                key=key))

        # —— DDL 渐进提醒 ——
        deadline = item.get("deadline")
        if status == STATUS_UNSUBMITTED and deadline is not None:
            stage = stage_for(deadline, now)
            if stage is not None:
                idx = STAGES.index(stage)
                # 已提醒过的最高阶段
                done_idx = max((STAGES.index(s) for s in st["stages"] if s in STAGES),
                               default=-1)
                if idx > done_idx:
                    level = STAGE_LEVEL[stage]
                    if not (quiet_now and level == "normal"):
                        events.append(Event(
                            kind="ddl", level=level,
                            title=STAGE_TITLE[stage],
                            body=f"{item.get('course')}《{item.get('title')}》"
                                 f"截止 {_fmt_deadline(deadline)}，尚未提交。",
                            key=key))
                        # 补记此前所有阶段，避免逐级重复轰炸
                        st["stages"] = STAGES[: idx + 1]
        st["status"] = status

    # 清理已消失作业的状态（课程结束/作业被撤下）
    for key in list(state.keys()):
        if key not in curr:
            del state[key]
    return events


def render_board(items: dict[str, dict], now: datetime) -> str:
    """把未交作业渲染成按紧迫度排序的 DDL 看板文本。"""
    todo = [it for it in items.values() if it.get("status") == STATUS_UNSUBMITTED]
    if not todo:
        return "✅ 没有未交作业，全部搞定。"
    todo.sort(key=lambda it: (it.get("deadline") is None,
                              it.get("deadline") or datetime.max))
    lines = [f"📋 未交作业看板（共 {len(todo)} 项）"]
    for it in todo:
        dl = it.get("deadline")
        if dl is None:
            tag = "（无截止时间）"
        else:
            delta = dl - now
            if delta.total_seconds() < 0:
                tag = f"已过期 {-delta.days} 天" if -delta.days >= 1 else "已过期"
            elif delta <= timedelta(hours=4):
                tag = f"🚨 只剩 {delta.seconds // 3600} 小时 {(delta.seconds % 3600) // 60} 分"
            elif delta <= timedelta(days=1):
                tag = "⏰ 1 天内截止"
            elif delta <= timedelta(days=3):
                tag = "3 天内截止"
            else:
                tag = f"截止 {_fmt_deadline(dl)}"
        lines.append(f"- {it.get('course')}《{it.get('title')}》 {tag}")
    return "\n".join(lines)
