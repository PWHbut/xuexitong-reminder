#!/usr/bin/env python3
"""临时探针 2（只读）：深挖 stu 页 JS 中各标签的请求构造 + 候选端点试参数。
打印 URL 时截断长参数值，避免会话相关参数完整进日志。校准后删除。
"""
from __future__ import annotations

import os
import re
import sys
from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from xxt_reminder.client import ChaoxingClient  # noqa: E402

SNIP_KEYS = ["资料", "资源", "download", "ananas", "notice", "score",
             "statistics", "exam-list", "topicList", "bbs", "knowledge",
             "cards", "tree", "folder", "chapter"]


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


def snippets(html: str, key: str, limit: int = 2, width: int = 300) -> None:
    low = html.lower()
    k = key.lower()
    idx, n = 0, 0
    while n < limit:
        i = low.find(k, idx)
        if i < 0:
            break
        seg = re.sub(r"\s+", " ", html[max(0, i - 120):i + width])
        print(f"    SNIP[{key}] …{seg}…")
        idx = i + len(k)
        n += 1


def try_url(client, label, url, params, referer):
    try:
        r = client._get(url, params=params, headers={"Referer": referer})
        body = r.text
        kind = "JSON" if body.lstrip().startswith(("{", "[")) else "HTML"
        print(f"  TRY {label}: status={r.status_code} len={len(body)} "
              f"kind={kind} li={body.count('<li')} tr={body.count('<tr')}")
        print(f"      final={redact(r.url)}")
        print(f"      text: {strip_tags(body)[:500]}")
        return body
    except Exception as exc:
        print(f"  TRY {label}: ERROR {exc}")
        return ""


def main() -> int:
    client = ChaoxingClient(os.environ["XXT_COOKIE"], throttle=1.0)
    courses = [c for c in client.list_courses() if not c["ended"]][:2]
    print(f"PROBE2 courses: {[c['name'] for c in courses]}")
    for course in courses:
        print("\n" + "=" * 70)
        print("COURSE:", course["name"], course["course_id"], course["class_id"])
        stu_url, f = client._enter_course(course)
        print("fields:", {k: (bool(v)) for k, v in f.items()})
        resp = client._get(stu_url)
        html = resp.text
        print("STU len:", len(html))

        # 隐藏字段全量（只打印 id/name，不打印值）
        hids = re.findall(r'<input[^>]*type="hidden"[^>]*>', html)
        names = []
        for h in hids:
            m = re.search(r'(?:id|name)="([^"]+)"', h)
            if m:
                names.append(m.group(1))
        print("hidden fields:", sorted(set(names)))

        # 全部锚点文本
        anchors = re.findall(r'<a[^>]+href="([^"]+)"[^>]*>([\s\S]*?)</a>', html)
        print(f"-- all anchors ({len(anchors)}):")
        for href, inner in anchors:
            print(f"   A [{strip_tags(inner)[:26]}] -> {redact(href)[:120]}")

        # iframe
        for src in re.findall(r'<iframe[^>]+src="([^"]+)"', html):
            print("  IFRAME:", redact(src))

        # 关键词上下文
        for key in SNIP_KEYS:
            snippets(html, key)

        # 章节结构统计
        print("chapter-class count:", html.count("chapter"),
              "| catalog:", html.count("catalog"),
              "| knowledgeid hits:", len(re.findall(r"knowledgeid=(\d+)", html)),
              "| objectid hits:", len(re.findall(r"objectid", html)))

        cid, clz, cpi = course["course_id"], course["class_id"], course["cpi"]
        base = {"courseId": cid, "classId": clz, "cpi": cpi, "ut": "s",
                "t": f["t"], "stuenc": f["enc"]}
        base2 = dict(base, enc=f["workEnc"])
        try_url(client, "EXAM stuenc",
                "https://mooc1.chaoxing.com/exam-ans/mooc2/exam/exam-list",
                base, stu_url)
        try_url(client, "EXAM workEnc",
                "https://mooc1.chaoxing.com/exam-ans/mooc2/exam/exam-list",
                base2, stu_url)
        topic_p = {"courseId": cid, "clazzId": clz, "cpi": cpi, "ut": "s",
                   "t": f["t"], "enc": f["enc"]}
        try_url(client, "TOPIC enc",
                "https://groupweb.chaoxing.com/course/topic/topicList",
                topic_p, stu_url)
    print("\nPROBE2 DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
