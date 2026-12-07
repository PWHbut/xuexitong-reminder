#!/usr/bin/env python3
"""临时探针 11（只读）：同进程内先跑一遍旧巡检再跑 bundle，验证统计页
是否在第二遍抓取时返回降级页面。校准后删除。
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from xxt_reminder.client import ChaoxingClient  # noqa: E402


def main() -> int:
    client = ChaoxingClient(os.environ["XXT_COOKIE"], throttle=1.0)
    items1 = client.fetch_all()
    print("PASS1 fetch_all items:", len(items1), flush=True)
    items2, extras = client.fetch_all_bundles()
    print("PASS2 bundle items:", len(items2), "courses:", len(extras))
    with_total = {name: ex["grades"].get("total")
                  for name, ex in extras.items()
                  if (ex.get("grades") or {}).get("total") is not None}
    print("PASS2 grades totals found:", len(with_total))
    for name, total in list(with_total.items())[:8]:
        print("   ", name, total)
    first = next(iter(extras))
    print("FIRST COURSE GRADES:", first, extras[first].get("grades"))
    print("\nPROBE11 DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
