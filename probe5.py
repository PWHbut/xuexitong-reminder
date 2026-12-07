#!/usr/bin/env python3
"""临时探针 5（只读）：course-stu.js 标签逻辑、通知/讨论端点、
资料与章节原始结构、已完成作业详情页分数。校准后删除。
"""
from __future__ import annotations

import os
import re
import sys
from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from xxt_reminder.client import ChaoxingClient, WORK_LIST_URL  # noqa: E402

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


def snip(text, key, limit=3, back=120, fwd=380, label=None):
    low, k, idx, n = text.lower(), key.lower(), 0, 0
    while n < limit:
        i = low.find(k, idx)
        if i < 0:
            break
        seg = re.sub(r"\s+", " ", text[max(0, i - back):i + fwd])
        print(f"    SNIP[{label or key}] …{seg}…")
        idx = i + len(k)
        n += 1


def try_url(client, label, url, params, referer, show=460):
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
    courses = [c for c in client.list_courses() if not c["ended"]][:2]
    print(f"PROBE5 courses: {[c['name'] for c in courses]}")

    # course-stu.js 标签逻辑（只需扒一次）
    js = client._get(MOOC2 + "/mooc2-ans/js/course-stu.js?v=2026-1125-1614").text
    print(f"course-stu.js len={len(js)}")
    for key in ("data-url", "coursenotices", "library-embed", "exam-list",
                "topicList", "stu-datalist", "studentcourse"):
        snip(js, key, limit=2, back=150, fwd=420)

    for course in courses:
        print("\n" + "=" * 70)
        print("COURSE:", course["name"], course["course_id"], course["class_id"])
        stu_url, f = client._enter_course(course)
        cid, clz, cpi = course["course_id"], course["class_id"], course["cpi"]
        stu_q = {"courseid": cid, "clazzid": clz, "cpi": cpi,
                 "enc": f["enc"], "t": f["t"], "v": 2, "pageHeader": -1,
                 "hideHead": 0}

        try_url(client, "NOTICES", MOOC2 + "/mooc2-ans/mycourse/coursenotices",
                stu_q, stu_url, show=600)
        try_url(client, "TOPIC-EMBED",
                MOOC2 + "/mooc2-ans/coursetopic/library-embed",
                stu_q, stu_url, show=400)

        # 资料原始行结构
        da = client._get(MOOC2 + "/mooc2-ans/coursedata/stu-datalist",
                         params=stu_q, headers={"Referer": stu_url}).text
        rows = re.findall(r'<li[^>]*>[\s\S]*?</li>', da)
        print(f"-- datalist li rows: {len(rows)}")
        for row in rows[:3]:
            print("   RAW ROW:", re.sub(r"\s+", " ", row)[:1100])
        snip(da, "folder", limit=2, back=80, fwd=220, label="folder-attr")

        # 章节原始结构：目录附近
        ch = client._get(MOOC2 + "/mooc2-ans/mycourse/studentcourse",
                         params=stu_q, headers={"Referer": stu_url}).text
        i = ch.find("目录")
        if i >= 0:
            print("   CHAPTER RAW:", re.sub(r"\s+", " ", ch[i:i + 1600]))

        # 已完成作业详情页找分数
        wl = client._get(WORK_LIST_URL, params={
            "courseId": cid, "classId": clz, "cpi": cpi, "ut": "s",
            "t": f["t"], "stuenc": f["enc"], "enc": f["workEnc"],
        }, headers={"Referer": stu_url})
        m = re.search(r'<li onclick="goTask\(this\);" data="([^"]+)"[^>]*'
                      r'aria-label="([^"]*已完成[^"]*)"', wl.text)
        if m:
            det = client._get(m.group(1), headers={"Referer": wl.url})
            text = strip_tags(det.text)
            print(f"-- work detail [{m.group(2)[:30]}] len={len(det.text)}")
            print("   DETAIL TEXT:", text[:700])
            for key in ("成绩", "得分", "分数", "满分"):
                snip(det.text, key, limit=1, back=60, fwd=120, label="detail-" + key)
        else:
            print("-- no completed work li found")

        # 考试：clazzId 风格再试两组
        exam_url = "https://mooc1.chaoxing.com/exam-ans/mooc2/exam/exam-list"
        try_url(client, "EXAM clazzId", exam_url,
                {"courseId": cid, "clazzId": clz, "cpi": cpi, "ut": "s",
                 "t": f["t"], "stuenc": f["enc"]}, stu_url)
        try_url(client, "EXAM clazzId-noenc", exam_url,
                {"courseId": cid, "clazzId": clz, "cpi": cpi, "ut": "s"},
                stu_url)
    print("\nPROBE5 DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
