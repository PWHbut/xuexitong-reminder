#!/usr/bin/env python3
"""临时探针 8（只读）：全量扫描考试页找有考试的课程并扒条目结构、
讨论话题 AJAX 接口、资料文件夹展开参数。校准后删除。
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


def main() -> int:
    client = ChaoxingClient(os.environ["XXT_COOKIE"], throttle=1.0)
    active = [c for c in client.list_courses() if not c["ended"]]
    print(f"PROBE8 active courses: {len(active)}")

    # 讨论 JS 接口（只扒一次）
    try:
        js = client._get(MOOC1 + "/mooc-ans/js/group/course-group-topic.js?v=2024-0530-1020").text
        urls = set(re.findall(r'["\']([^"\']*(?:topic|bbs)[^"\']*)["\']', js, flags=re.I))
        print("-- group-topic JS urls:")
        for u in sorted(urls):
            if "/" in u and len(u) < 130:
                print("   JSURL:", u)
    except Exception as exc:
        print("group-topic JS ERROR", exc)

    found_exam = 0
    for course in active:
        try:
            stu_url, f = client._enter_course(course)
            html = client._get(stu_url).text
            oldenc = _hidden(html, "oldenc") or ""
            openc = _hidden(html, "openc") or ""
            r = client._get(MOOC1 + "/exam/test", params={
                "courseId": course["course_id"], "classId": course["class_id"],
                "ut": "s", "cpi": course["cpi"], "openc": openc,
                "enc": oldenc}, headers={"Referer": stu_url})
            body = r.text
            text = strip_tags(body)
            empty = "暂无内容" in text
            print(f"EXAMSCAN {course['name']}: len={len(body)} "
                  f"li={body.count('<li')} empty={empty}")
            if not empty and found_exam < 2:
                found_exam += 1
                print("   EXAM TEXT:", text[:900])
                for m in re.finditer(r'<li[^>]*>[\s\S]{0,600}?</li>', body):
                    seg = m.group(0)
                    if any(k in seg for k in ("待做", "已完成", "已过期", "待批阅")):
                        print("   EXAM LI:", re.sub(r"\s+", " ", seg)[:1000])
                        break
                i = body.find("exam")
                if i >= 0:
                    print("   EXAM RAW:", re.sub(r"\s+", " ", body[i - 100:i + 800]))
        except Exception as exc:
            print(f"EXAMSCAN {course['name']}: ERROR {exc}")

    # 讨论页正文后半段（第一门课）
    c0 = active[0]
    stu_url, f = client._enter_course(c0)
    html = client._get(stu_url).text
    oldenc = _hidden(html, "oldenc") or ""
    openc = _hidden(html, "openc") or ""
    gt = client._get(MOOC1 + "/bbscircle/grouptopic", params={
        "courseId": c0["course_id"], "clazzid": c0["class_id"], "ut": "s",
        "enc": oldenc, "cpi": c0["cpi"], "openc": openc},
        headers={"Referer": stu_url}).text
    print("GROUPTOPIC text[600:2400]:", strip_tags(gt)[600:2400])

    # 资料文件夹展开参数（第二门课）
    c1 = active[1]
    stu1, f1 = client._enter_course(c1)
    stu_q1 = {"courseid": c1["course_id"], "clazzid": c1["class_id"],
              "cpi": c1["cpi"], "enc": f1["enc"], "t": f1["t"],
              "v": 2, "pageHeader": -1, "hideHead": 0}
    da = client._get(MOOC2 + "/mooc2-ans/coursedata/stu-datalist",
                     params=stu_q1, headers={"Referer": stu1}).text
    fm = re.search(r'<ul[^>]*class="dataBody_td"[^>]*type="afolder"[^>]*>', da)
    if fm:
        fid_m = re.search(r'id="(\d+)"', fm.group(0))
        folder_id = fid_m.group(1) if fid_m else ""
        print("folder id:", folder_id)
        for key in ("folderId", "id", "parentId", "puid"):
            try:
                r = client._get(MOOC2 + "/mooc2-ans/coursedata/stu-datalist",
                                params=dict(stu_q1, **{key: folder_id}),
                                headers={"Referer": stu1})
                names = re.findall(r'dataName="([^"]+)"', r.text)[:8]
                print(f"  FOLDER param {key}: len={len(r.text)} names={names}")
            except Exception as exc:
                print(f"  FOLDER param {key}: ERROR {exc}")
    print("\nPROBE8 DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
