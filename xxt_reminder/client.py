"""查询核心：对学习通网页版的只读访问。

只调用读取类接口；本文件不出现任何提交/保存/答题相关请求。
接口地址集中在本文件顶部常量区——学习通改版时只需在这里校准，
提醒引擎、通知、调度都不受影响。

注意：接口返回结构以网页版当前实现为准，首次在自己账号上运行时，
请先执行 `python run.py status --probe` 确认会话有效，
再执行一次 `python run.py check --dry-run` 核对解析结果。
"""
from __future__ import annotations

import re
import time
from datetime import datetime

import requests

# —— 接口常量区（校准点） ——
SPACE_INDEX = "https://i.mooc.chaoxing.com/space/index.shtml"
COURSE_LIST_URL = "https://mooc1-2.chaoxing.com/mooc-ans/visit/courselistdata"
# 每门课的作业列表页（网页版），解析其中的作业名/状态/截止时间
WORK_LIST_URL = "https://mooc1-2.chaoxing.com/mooc-ans/work/task-list"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36")

STATUS_MAP = {
    "未交": "未交", "待做": "未交", "未完成": "未交",
    "待批阅": "待批阅", "待批": "待批阅",
    "已完成": "已完成", "已批阅": "已完成", "已交": "待批阅",
}

_DEADLINE_RE = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})\s+(\d{1,2}):(\d{2})")


class SessionExpired(Exception):
    """会话失效：需要用户重新扫码登录。"""


class ChaoxingClient:
    def __init__(self, cookie: str, throttle: float = 0.8):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, "Cookie": cookie})
        self.throttle = throttle
        self._last = 0.0

    def _get(self, url: str, **kw) -> requests.Response:
        wait = self.throttle - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        resp = self.session.get(url, timeout=30, **kw)
        self._last = time.time()
        if "passport2.chaoxing.com" in resp.url or "login" in resp.url:
            raise SessionExpired("被重定向到登录页，会话已失效")
        return resp

    def probe(self) -> bool:
        """探测会话是否有效（只读）。"""
        try:
            self._get(SPACE_INDEX)
            return True
        except SessionExpired:
            return False

    def list_courses(self) -> list[dict]:
        """返回在学课程 [{course_id, class_id, name}]。"""
        resp = self._get(COURSE_LIST_URL, params={
            "courseType": 1, "courseFolderId": 0, "courseFolderSize": 0,
        })
        data = resp.json()
        courses = []
        for channel in data.get("channelList", []):
            content = channel.get("content", {}) or {}
            course_data = (content.get("course", {}) or {}).get("data", []) or []
            for c in course_data:
                courses.append({
                    "course_id": str(c.get("id", "")),
                    "class_id": str(content.get("id", "")),
                    "name": c.get("name", "未知课程"),
                })
        return courses

    def list_homework(self, course: dict) -> list[dict]:
        """解析单门课作业列表页，返回作业 dict 列表。

        页面结构变化时，校准点是下面的状态词与时间正则。
        """
        resp = self._get(WORK_LIST_URL, params={
            "courseId": course["course_id"], "classId": course["class_id"],
        })
        html = resp.text
        items = []
        # 作业条目通常成块出现：标题、状态、截止时间在同一块文本里
        blocks = re.split(r"(?=<li|class=\"[^\"]*work[^\"]*\")", html)
        for block in blocks:
            title_m = re.search(r'title="([^"]{2,80})"', block) or \
                      re.search(r">([^<>\n]{2,80})</a>", block)
            if not title_m:
                continue
            title = title_m.group(1).strip()
            status = None
            for word, mapped in STATUS_MAP.items():
                if word in block:
                    status = mapped
                    break
            if status is None:
                continue
            deadline = None
            dl_m = _DEADLINE_RE.search(block)
            if dl_m:
                y, mo, d, h, mi = (int(x) for x in dl_m.groups())
                deadline = datetime(y, mo, d, h, mi)
            items.append({
                "key": f"{course['course_id']}|{title}",
                "course": course["name"],
                "title": title,
                "status": status,
                "deadline": deadline,
                "score": None,
                "max_score": None,
            })
        return items

    def fetch_all(self) -> dict[str, dict]:
        """全量巡检：所有在学课程的全部作业，返回 key -> item。"""
        all_items: dict[str, dict] = {}
        for course in self.list_courses():
            for item in self.list_homework(course):
                all_items[item["key"]] = item
        return all_items
