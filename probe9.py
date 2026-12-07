#!/usr/bin/env python3
"""临时探针 9（只读）：考试条目原始 markup + groupweb topicList 用 oldenc 重试。
校准后删除。
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from xxt_reminder.client import ChaoxingClient, _hidden  # noqa: E402

MOOC1 = "https://mooc1.chaoxing.com"


def strip_tags(html: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", " ", html)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def main() -> int:
    client = ChaoxingClient(os.environ["XXT_COOKIE"], throttle=1.0)
    active = [c for c in client.list_courses() if not c["ended"]]

    # 找一门有考试的课
    target = next((c for c in active if c["name"] == "公共日语"), active[4])
    print("EXAM COURSE:", target["name"])
    stu_url, f = client._enter_course(target)
    html = client._get(stu_url).text
    oldenc = _hidden(html, "oldenc") or ""
    openc = _hidden(html, "openc") or ""
    r = client._get(MOOC1 + "/exam/test", params={
        "courseId": target["course_id"], "classId": target["class_id"],
        "ut": "s", "cpi": target["cpi"], "openc": openc, "enc": oldenc},
        headers={"Referer": stu_url})
    body = r.text
    i = body.find("考试时间")
    print("EXAM RAW:", re.sub(r"\s+", " ", body[max(0, i - 1400):i + 900])
          if i >= 0 else "no 考试时间 found")

    # groupweb topicList + oldenc
    c0 = active[0]
    stu0, f0 = client._enter_course(c0)
    html0 = client._get(stu0).text
    oldenc0 = _hidden(html0, "oldenc") or ""
    bbsid0 = _hidden(html0, "bbsid") or ""
    for label, params in (
        ("TOPICLIST oldenc", {
            "courseId": c0["course_id"], "clazzId": c0["class_id"],
            "bbsid": bbsid0, "cpi": c0["cpi"], "ut": "s",
            "t": f0["t"], "enc": oldenc0}),
        ("TOPICLIST oldenc-nobbs", {
            "courseId": c0["course_id"], "clazzId": c0["class_id"],
            "cpi": c0["cpi"], "ut": "s", "t": f0["t"], "enc": oldenc0}),
    ):
        try:
            r = client._get("https://groupweb.chaoxing.com/course/topic/topicList",
                            params=params, headers={"Referer": stu0})
            print(f"{label}: status={r.status_code} len={len(r.text)} "
                  f"text: {strip_tags(r.text)[:420]}")
        except Exception as exc:
            print(f"{label}: ERROR {exc}")
    print("\nPROBE9 DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
