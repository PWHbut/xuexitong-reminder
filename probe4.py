#!/usr/bin/env python3
"""临时探针 4（只读）：验证 stu 原始参数假设、扒全部外部 JS 端点、
作业列表原始 HTML 找分数、章节页与学习记录页结构。校准后删除。
"""
from __future__ import annotations

import os
import re
import sys
from urllib.parse import urljoin, urlparse, parse_qsl, urlencode, urlunparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from xxt_reminder.client import ChaoxingClient, _hidden, WORK_LIST_URL  # noqa: E402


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


def try_url(client, label, url, params, referer, show=420, method="GET"):
    try:
        if method == "POST":
            r = client.session.post(url, data=params,
                                    headers={"Referer": referer}, timeout=60)
        else:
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
    print(f"PROBE4 courses: {[c['name'] for c in courses]}")
    for course in courses:
        print("\n" + "=" * 70)
        print("COURSE:", course["name"], course["course_id"], course["class_id"])
        stu_url, f = client._enter_course(course)
        html = client._get(stu_url).text
        exam_enc = _hidden(html, "examEnc")
        bbsid = _hidden(html, "bbsid")
        fid = _hidden(html, "fid")

        # 全部 script src + 扒端点
        srcs = re.findall(r'<script[^>]+src="([^"]+)"', html)
        print(f"-- script srcs ({len(srcs)}):")
        for s in srcs:
            print("   SRC:", s[:110])
        fetched = 0
        for src in srcs:
            if any(k in src for k in ("jquery", "nicescroll", "ServerHost")):
                continue
            if fetched >= 4:
                break
            try:
                js = client._get(urljoin(stu_url, src)).text
            except Exception as exc:
                print(f"   JS {src[:70]} ERROR {exc}")
                continue
            fetched += 1
            urls = set(re.findall(
                r'["\']([^"\']{0,110}?(?:notice|exam|topic|datalist|statistics|score|chapter|tree|bbs|studentcourse)[^"\']{0,60}?)["\']',
                js, flags=re.I))
            hits = [u for u in sorted(urls) if "/" in u]
            print(f"   JS {src[:80]} len={len(js)} urlhits={len(hits)}")
            for u in hits[:12]:
                print("     JSURL:", u)

        # inline JS 里 notice / data-url 的上下文（跳过 css/link 行）
        low = html.lower()
        idx, shown = 0, 0
        while shown < 6:
            i = low.find("notice", idx)
            if i < 0:
                break
            seg = html[max(0, i - 60):i + 200]
            idx = i + 6
            if ".css" in seg or "link href" in seg:
                continue
            print("   SNIP[notice] …", re.sub(r"\s+", " ", seg), "…")
            shown += 1

        cid, clz, cpi = course["course_id"], course["class_id"], course["cpi"]
        stu_q = {"courseid": cid, "clazzid": clz, "cpi": cpi,
                 "enc": f["enc"], "t": f["t"], "v": 2, "pageHeader": -1,
                 "hideHead": 0}

        # 作业列表原始 li：找分数
        wl = client._get(WORK_LIST_URL, params={
            "courseId": cid, "classId": clz, "cpi": cpi, "ut": "s",
            "t": f["t"], "stuenc": f["enc"], "enc": f["workEnc"],
        }, headers={"Referer": stu_url})
        blocks = re.findall(r'<li onclick="goTask\(this\);"[\s\S]*?</li>', wl.text)
        print(f"-- work list li blocks: {len(blocks)}")
        for b in blocks:
            if "已完成" in b or "待批阅" in b:
                print("   RAW LI:", re.sub(r"\s+", " ", b)[:900])
                break

        # 章节页（stu 原始参数）
        ch = try_url(client, "CHAPTER stu-q",
                     "https://mooc2-ans.chaoxing.com/mooc2-ans/mycourse/studentcourse",
                     stu_q, stu_url, show=500)
        if ch:
            print("   CHAPTER hits: chapterLi=", ch.count("chapter"),
                  "| 知识点:", ch.count("知识点"),
                  "| 已完成:", ch.count("已完成"),
                  "| 未完成:", ch.count("未完成"),
                  "| knowledgeId:", len(re.findall(r"knowledgeid", ch, re.I)))

        # 资料页（stu 原始参数）
        da = try_url(client, "DATA stu-q",
                     "https://mooc2-ans.chaoxing.com/mooc2-ans/coursedata/stu-datalist",
                     stu_q, stu_url, show=600)
        if da:
            print("   DATA hits: ananas:", da.count("ananas"),
                  "| download:", da.lower().count("download"),
                  "| objectid:", da.count("objectid"),
                  "| fileName:", da.count("fileName"),
                  "| .pdf:", da.lower().count(".pdf"),
                  "| .mp4:", da.lower().count(".mp4"))

        # 考试：stuenc + enc=examEnc 组合
        try_url(client, "EXAM stuenc+examEnc",
                "https://mooc1.chaoxing.com/exam-ans/mooc2/exam/exam-list",
                {"courseId": cid, "classId": clz, "cpi": cpi, "ut": "s",
                 "t": f["t"], "stuenc": f["enc"], "enc": exam_enc}, stu_url)

        # 讨论：POST 试一次 + 带 fid
        try_url(client, "TOPIC post",
                "https://groupweb.chaoxing.com/course/topic/topicList",
                {"courseId": cid, "clazzId": clz, "bbsid": bbsid,
                 "cpi": cpi, "ut": "s", "t": f["t"], "enc": f["enc"],
                 "fid": fid or ""}, stu_url, method="POST")

        # 学习记录（stat2）
        try_url(client, "STUDY-DATA stu-q",
                "https://stat2-ans.chaoxing.com/study-data/index",
                stu_q, stu_url, show=300)
    print("\nPROBE4 DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
