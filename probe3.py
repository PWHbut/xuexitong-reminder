#!/usr/bin/env python3
"""临时探针 3（只读）：提取全部导航 data-url、外部 JS 的标签请求逻辑，
并用 examEnc / bbsid / stu-datalist 组合重试考试、讨论、资料端点。校准后删除。
"""
from __future__ import annotations

import os
import re
import sys
from urllib.parse import urljoin, urlparse, parse_qsl, urlencode, urlunparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from xxt_reminder.client import ChaoxingClient, _hidden  # noqa: E402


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


def snip(text: str, key: str, limit: int = 2, back: int = 100, fwd: int = 320):
    low, k, idx, n = text.lower(), key.lower(), 0, 0
    while n < limit:
        i = low.find(k, idx)
        if i < 0:
            break
        seg = re.sub(r"\s+", " ", text[max(0, i - back):i + fwd])
        print(f"    SNIP[{key}] …{seg}…")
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
    print(f"PROBE3 courses: {[c['name'] for c in courses]}")
    for course in courses:
        print("\n" + "=" * 70)
        print("COURSE:", course["name"], course["course_id"], course["class_id"])
        stu_url, f = client._enter_course(course)
        html = client._get(stu_url).text

        # 全部导航 data-url
        print("-- nav data-url items:")
        for tag in re.findall(r'<a[^>]*data-url="([^"]+)"[^>]*>', html):
            pass
        for m in re.finditer(r'<a([^>]*)>', html):
            attrs = m.group(1)
            du = re.search(r'data-url="([^"]+)"', attrs)
            if not du:
                continue
            ti = re.search(r'title="([^"]+)"', attrs)
            print(f"   NAV [{ti.group(1) if ti else '?'}] -> {du.group(1)}")

        # 外部 JS：找与课程页相关的脚本，扒 ajax 端点
        srcs = re.findall(r'<script[^>]+src="([^"]+)"', html)
        print(f"-- script srcs: {len(srcs)}")
        js_keys = ["notice", "exam", "topic", "datalist", "data-list",
                   "statistics", "score", "chapter", "tree", "bbs"]
        fetched = 0
        for src in srcs:
            low = src.lower()
            if not any(k in low for k in ("course", "stu", "learn", "nav", "mooc")):
                continue
            if fetched >= 3:
                break
            full = urljoin(stu_url, src)
            try:
                js = client._get(full).text
            except Exception as exc:
                print(f"   JS {src[:80]} ERROR {exc}")
                continue
            fetched += 1
            print(f"   JS {src[:100]} len={len(js)}")
            urls = set(re.findall(
                r'["\']([^"\']*(?:notice|exam|topic|datalist|statistics|score|chapter|tree|bbs)[^"\']*)["\']',
                js, flags=re.I))
            for u in sorted(urls)[:14]:
                if len(u) < 90 and ("/" in u or "?" in u):
                    print("     JSURL:", u)
            for key in ("data-url", "dataUrl", "examEnc", "bbsid"):
                if key in js:
                    snip(js, key, limit=1, back=80, fwd=260)

        cid, clz, cpi = course["course_id"], course["class_id"], course["cpi"]
        exam_enc = _hidden(html, "examEnc")
        bbsid = _hidden(html, "bbsid")
        print("examEnc present:", bool(exam_enc), "| bbsid present:", bool(bbsid))

        exam_url = "https://mooc1.chaoxing.com/exam-ans/mooc2/exam/exam-list"
        try_url(client, "EXAM enc=examEnc", exam_url,
                {"courseId": cid, "classId": clz, "cpi": cpi, "ut": "s",
                 "t": f["t"], "enc": exam_enc}, stu_url)
        try_url(client, "EXAM stuenc=examEnc", exam_url,
                {"courseId": cid, "classId": clz, "cpi": cpi, "ut": "s",
                 "t": f["t"], "stuenc": exam_enc}, stu_url)
        topic_url = "https://groupweb.chaoxing.com/course/topic/topicList"
        try_url(client, "TOPIC bbsid", topic_url,
                {"courseId": cid, "clazzId": clz, "bbsid": bbsid,
                 "cpi": cpi, "ut": "s", "t": f["t"], "enc": f["enc"]}, stu_url)
        try_url(client, "TOPIC bbsid-nocpi", topic_url,
                {"courseId": cid, "clazzId": clz, "bbsid": bbsid,
                 "enc": f["enc"]}, stu_url)
        data_url = "https://mooc2-ans.chaoxing.com/mooc2-ans/coursedata/stu-datalist"
        body = try_url(client, "DATA stuenc", data_url,
                       {"courseId": cid, "classId": clz, "cpi": cpi, "ut": "s",
                        "t": f["t"], "stuenc": f["enc"], "enc": f["workEnc"]},
                       stu_url, show=700)
        if body:
            print("   DATA file-ish hits:",
                  "| ananas:", body.count("ananas"),
                  "| download:", body.lower().count("download"),
                  "| objectid:", body.count("objectid"),
                  "| .pdf:", body.lower().count(".pdf"),
                  "| .ppt:", body.lower().count(".ppt"),
                  "| .doc:", body.lower().count(".doc"),
                  "| .mp4:", body.lower().count(".mp4"))
            for m in re.finditer(r'(?:href|data|url)="([^"]*(?:download|ananas|object)[^"]*)"',
                                 body):
                print("   DATA LINK:", redact(m.group(1))[:170])
                break
    print("\nPROBE3 DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
