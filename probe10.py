#!/usr/bin/env python3
"""临时探针 10（只读）：按生产路径复现 _fetch_statistics 并 dump 原始文本。"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from xxt_reminder.client import ChaoxingClient, _text_of, STATISTICS_URL  # noqa: E402


def main() -> int:
    client = ChaoxingClient(os.environ["XXT_COOKIE"], throttle=1.0)
    course = [c for c in client.list_courses() if not c["ended"]][0]
    print("COURSE:", course["name"])
    stu_url, f = client._enter_course(course)
    print("oldenc present:", bool(f.get("oldenc")), "| openc present:",
          bool(f.get("openc")))
    # 先按生产顺序：作业列表 -> 考试 -> 通知 -> 统计
    items = client.list_homework(course, stu_url, f)
    print("homework items:", len(items))
    ex = client.fetch_extras(course, stu_url, f)
    print("GRADES RESULT:", ex.get("grades"))
    print("EXAMS:", len(ex.get("exams") or []),
          "| NOTICES:", len(ex.get("notices") or []),
          "| CHAPTERS:", {k: ex["chapters"].get(k) for k in ("done", "total")},
          "| MATERIALS:", len(ex.get("materials") or []))
    # 原始统计页文本
    resp = client._get(STATISTICS_URL, params=client._old_q(course, f),
                       headers={"Referer": stu_url})
    text = _text_of(resp.text)
    print("STAT final url host:", resp.url.split("/")[2], "len:", len(resp.text))
    i = text.find("我的成绩")
    print("STAT SNIP:", text[max(0, i - 200):i + 200] if i >= 0 else "(no 我的成绩)")
    j = text.find("所占权重")
    print("STAT SNIP2:", text[max(0, j - 100):j + 200] if j >= 0 else "(no 所占权重)")
    print("\nPROBE10 DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
