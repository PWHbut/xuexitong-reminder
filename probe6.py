#!/usr/bin/env python3
"""临时探针 6（只读）：moduleMap 全模板、通知正确参数、资料/章节原始行、
讨论 grouptopic 与考试模板实测、详情页分数原始结构。校准后删除。
"""
from __future__ import annotations

import os
import re
import sys
from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from xxt_reminder.client import ChaoxingClient, _hidden, WORK_LIST_URL  # noqa: E402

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


def try_url(client, label, url, params, referer, show=520):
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

    sh = client._get(MOOC2 + "/mooc2-ans/js/ServerHost.js?2020-0923-1630").text
    print("ServerHost.js:\n", sh[:2600])
    js = client._get(MOOC2 + "/mooc2-ans/js/course-stu.js?v=2026-1125-1614").text
    print("-- moduleMap entries:")
    for m in re.finditer(r'moduleMap\.set\("([^"]+)",\s*([^;]+)\);', js):
        print(f"   MAP [{m.group(1)}] = {m.group(2)[:260]}")
    i = js.find("moduleMap.get")
    if i >= 0:
        print("   GETCTX:", re.sub(r"\s+", " ", js[i - 200:i + 700]))

    course = [c for c in client.list_courses() if not c["ended"]][0]
    print("\nCOURSE:", course["name"], course["course_id"], course["class_id"])
    stu_url, f = client._enter_course(course)
    html = client._get(stu_url).text
    openc = _hidden(html, "openc") or ""
    cid, clz, cpi = course["course_id"], course["class_id"], course["cpi"]
    stu_q = {"courseid": cid, "clazzid": clz, "cpi": cpi,
             "enc": f["enc"], "t": f["t"], "v": 2, "pageHeader": -1,
             "hideHead": 0}
    mdom = re.search(r'mooc1Domain\s*=\s*"([^"]+)"', html + js)
    mooc1 = mdom.group(1) if mdom else "https://mooc1.chaoxing.com/mooc-ans"
    print("mooc1Domain:", mooc1, "| openc present:", bool(openc))

    # 通知：JS 原样参数
    nb = try_url(client, "NOTICES exact",
                 MOOC2 + "/mooc2-ans/mycourse/coursenotices",
                 {"courseId": cid, "clazzId": clz, "cpi": cpi}, stu_url,
                 show=700)
    if nb:
        print("   NOTICE RAW:", re.sub(r"\s+", " ", nb)[:800])

    # 讨论：grouptopic 模板实测
    try_url(client, "GROUPTOPIC",
            mooc1 + "/bbscircle/grouptopic",
            {"courseId": cid, "clazzid": clz, "ut": "s", "enc": f["enc"],
             "cpi": cpi, "openc": openc}, stu_url, show=600)

    # 资料原始行：第一个文件名附近
    da = client._get(MOOC2 + "/mooc2-ans/coursedata/stu-datalist",
                     params=stu_q, headers={"Referer": stu_url}).text
    fm = re.search(r"\.(?:mp4|pdf|pptx?|docx?|xlsx?|zip)", da)
    if fm:
        s0 = max(0, fm.start() - 1500)
        print("   DATA RAW:", re.sub(r"\s+", " ", da[s0:fm.start() + 700]))
    for m in re.finditer(r'href="([^"]*[Dd]ownload[^"]*)"', da):
        print("   DATA DL-HREF:", redact(m.group(1))[:200])
        break
    for m in re.finditer(r'(data-[a-zA-Z]+)="([^"]{0,80})"', da):
        if any(k in m.group(1) for k in ("id", "url", "type", "object")):
            print("   DATA ATTR:", m.group(1), "=", m.group(2)[:80])
            break

    # 章节原始行：chapter_body 内前段
    ch = client._get(MOOC2 + "/mooc2-ans/mycourse/studentcourse",
                     params=stu_q, headers={"Referer": stu_url}).text
    i = ch.find("chapter_body")
    if i >= 0:
        print("   CHAPTER RAW:", re.sub(r"\s+", " ", ch[i:i + 2400]))

    # 详情页分数原始结构
    wl = client._get(WORK_LIST_URL, params={
        "courseId": cid, "classId": clz, "cpi": cpi, "ut": "s",
        "t": f["t"], "stuenc": f["enc"], "enc": f["workEnc"],
    }, headers={"Referer": stu_url})
    m = re.search(r'<li onclick="goTask\(this\);" data="([^"]+)"[^>]*'
                  r'aria-label="([^"]*已完成[^"]*)"', wl.text)
    if m:
        det = client._get(m.group(1), headers={"Referer": wl.url}).text
        j = det.find("打分")
        if j >= 0:
            print("   DETAIL RAW:", re.sub(r"\s+", " ", det[max(0, j - 500):j + 300]))
    print("\nPROBE6 DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
