#!/usr/bin/env python3
"""临时探针（只读）：摸清课程 stu 页上 考试/通知/成绩/章节/讨论 标签的
真实链接与列表页结构，结果打印到 Actions 日志供校准。校准完成后删除。

安全：打印 URL 时把 enc/t 等长参数值截断，避免把会话相关参数完整写进日志。
"""
from __future__ import annotations

import os
import re
import sys
from urllib.parse import urljoin, urlparse, parse_qsl, urlencode, urlunparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from xxt_reminder.client import ChaoxingClient, COURSE_ENTER_URL  # noqa: E402

TEXT_KEYS = ["考试", "通知", "公告", "成绩", "章节", "讨论", "课件", "话题", "统计"]
URL_KEYS = ["exam", "notice", "score", "chapter", "discuss", "bbs",
            "statistic", "topic", "talk", "grade", "sign", "task"]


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
    courses = [c for c in client.list_courses() if not c["ended"]][:3]
    print(f"PROBE courses: {[c['name'] for c in courses]}")
    seen_tabs: dict[str, str] = {}
    for course in courses:
        print("\n" + "=" * 70)
        print("COURSE:", course["name"], course["course_id"], course["class_id"])
        resp = client._get(COURSE_ENTER_URL, params={
            "courseid": course["course_id"], "clazzid": course["class_id"],
            "vc": 1, "cpi": course["cpi"], "ismooc2": 1, "v": 2,
        })
        stu_url, html = resp.url, resp.text
        print("STU_URL:", redact(stu_url), "len:", len(html))
        print("TITLE:", (re.search(r"<title>([^<]*)</title>", html) or
                       re.search(r"", "")).group(1) if "<title>" in html else "?")

        # 1) 所有 a 标签：文本或 href 命中关键词的
        anchors = re.findall(r'<a[^>]+href="([^"]+)"[^>]*>([\s\S]*?)</a>', html)
        print(f"-- anchors total: {len(anchors)}")
        for href, inner in anchors:
            text = strip_tags(inner)
            low = href.lower()
            if any(k in text for k in TEXT_KEYS) or any(k in low for k in URL_KEYS):
                print(f"  A [{text[:30]}] -> {redact(href)}")
                if href.startswith(("http", "/")) and "javascript" not in href:
                    seen_tabs.setdefault(href, text[:20])

        # 2) 脚本/属性里出现的站内 URL
        cand = set(re.findall(r'["\'](/(?:mooc2-ans|mooc-ans|mooc2|exam-ans)[^"\']+)["\']', html))
        cand |= set(re.findall(r'["\'](https?://[^"\']*chaoxing\.com[^"\']+)["\']', html))
        hit = [u for u in sorted(cand) if any(k in u.lower() for k in URL_KEYS)]
        print(f"-- script urls matching keys: {len(hit)}")
        for u in hit[:25]:
            print("  U", redact(u))
            if u.startswith(("http", "/")):
                seen_tabs.setdefault(u, "script")

        # 3) 逐个抓取发现的标签页，看结构
        print(f"-- fetching up to 8 tab pages")
        n = 0
        for href in list(seen_tabs):
            if n >= 8:
                break
            full = urljoin(stu_url, href)
            if "chaoxing.com" not in full:
                continue
            n += 1
            try:
                r = client._get(full, headers={"Referer": stu_url})
                body = r.text
                kind = "JSON" if body.lstrip().startswith(("{", "[")) else "HTML"
                print(f"  TAB {redact(full)}")
                print(f"      status={r.status_code} final={redact(r.url)} "
                      f"len={len(body)} kind={kind} li={body.count('<li')} "
                      f"tr={body.count('<tr')}")
                print(f"      text: {strip_tags(body)[:420]}")
            except Exception as exc:
                print(f"  TAB {redact(full)} ERROR {exc}")
        seen_tabs.clear()
    print("\nPROBE DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
