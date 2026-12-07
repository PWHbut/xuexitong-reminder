#!/usr/bin/env python3
"""临时探针 12（只读）：最小请求量复测统计页（验证限流降级是否恢复）。"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from xxt_reminder.client import ChaoxingClient  # noqa: E402


def main() -> int:
    client = ChaoxingClient(os.environ["XXT_COOKIE"], throttle=1.0)
    course = [c for c in client.list_courses() if not c["ended"]][0]
    stu_url, f = client._enter_course(course)
    grades = client._fetch_statistics(course, stu_url, f)
    print("COURSE:", course["name"], "| GRADES:", grades)
    print("\nPROBE12 DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
