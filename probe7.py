#!/usr/bin/env python3
"""临时探针 7（只读）：oldenc 三连测（考试/成绩统计/讨论）+
章节条目与资料文件夹原始 markup。校准后删除。
"""
from __future__ import annotations

import os
import re
import sys
from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from xxt_reminder.client import ChaoxingClient, _hidden  # noqa: E402

MOOC1 = "https://mooc1.chaoxing.com"
MOOC2 = "https://mooc2-ans.chaoxing.com"


def redact(url: str) -> str:
    try:
        p = urlparse(url)
        qs = [(k, (v[:6] + "…" if len(v) > 12 else v))
              for k, v in parse_qsl(p.query)]
        return urlunparse(p._replace(query=urlencode(qs)))
    except Exception:
        return url[:160]


def strip_tags(html: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", " ", html)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def try_url(client, label, url, params, referer, show=650):
    try:
        r = client._get(url, params=params, headers={"Referer": referer})
        body = r.text
        kind = "JSON" if body.lstrip().startswith(("{", "[")) else "HTML"
        print(f"  TRY {label}: status={r.status_code} len={len(body)} "
              f"kind={kind} li={body.count('<li')} tr={body.count('<tr')}")
        print(f"      final={redact(r.url)}")
        print(f"      text: {strip_tags(body)[:show]}")
        return body
    except Exception as exc:
        print(f"  TRY {label}: ERROR {exc}")
        return ""


def main() -> int:
    client = ChaoxingClient(os.environ["XXT_COOKIE"], throttle=1.0)
    active = [c for c in client.list_courses() if not c["ended"]]
    course = active[0]
    print("COURSE:", course["name"], course["course_id"], course["class_id"])
    stu_url, f = client._enter_course(course)
    html = client._get(stu_url).text
    oldenc = _hidden(html, "oldenc") or ""
    openc = _hidden(html, "openc") or ""
    cid, clz, cpi = course["course_id"], course["class_id"], course["cpi"]
    print("oldenc present:", bool(oldenc), "| openc present:", bool(openc))

    try_url(client, "EXAM test oldenc", MOOC1 + "/exam/test",
            {"courseId": cid, "classId": clz, "ut": "s", "cpi": cpi,
             "openc": openc, "enc": oldenc}, stu_url, show=800)
    try_url(client, "STATISTICS oldenc", MOOC1 + "/moocAnalysis/statistics-std",
            {"courseId": cid, "classId": clz, "ut": "s", "cpi": cpi,
             "openc": openc, "enc": oldenc}, stu_url, show=800)
    tb = try_url(client, "GROUPTOPIC oldenc", MOOC1 + "/bbscircle/grouptopic",
                 {"courseId": cid, "clazzid": clz, "ut": "s", "enc": oldenc,
                  "cpi": cpi, "openc": openc}, stu_url, show=800)
    if tb:
        i = tb.find("topic")
        print("   TOPIC RAW:", re.sub(r"\s+", " ", tb[max(0, i - 200):i + 900]) if i >= 0 else "(no 'topic' str)")

    # 第二门课：章节条目 + 资料文件夹 markup
    course2 = active[1]
    print("\nCOURSE2:", course2["name"])
    stu2, f2 = client._enter_course(course2)
    stu_q2 = {"courseid": course2["course_id"], "clazzid": course2["class_id"],
              "cpi": course2["cpi"], "enc": f2["enc"], "t": f2["t"],
              "v": 2, "pageHeader": -1, "hideHead": 0}
    ch = client._get(MOOC2 + "/mooc2-ans/mycourse/studentcourse",
                     params=stu_q2, headers={"Referer": stu2}).text
    i = ch.find("chapter_body")
    print("   CHAPTER2 RAW:", re.sub(r"\s+", " ", ch[i:i + 2600]) if i >= 0 else "?")
    da = client._get(MOOC2 + "/mooc2-ans/coursedata/stu-datalist",
                     params=stu_q2, headers={"Referer": stu2}).text
    rows = re.findall(r'<ul[^>]*class="dataBody_td"[^>]*>', da)
    print(f"   DATA2 rows: {len(rows)}")
    for r in rows[:4]:
        print("   DATA2 UL:", r[:400])
    print("\nPROBE7 DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
