"""查询核心：对学习通网页版的只读访问（2026-12-07 已按真实账号校准）。

只调用读取类接口；本文件不出现任何提交/保存/答题相关请求。

校准结论（与真实页面逐项核对过）：
1. 课程列表 courselistdata 返回 HTML，不是 JSON。课程块为
   <li class="course clearfix" courseId=".." clazzId=".." personId="..">，
   课名在 <span class="course-name ..." title="..">，已结束课程块内有
   「课程已结束」徽标，据此跳过。
2. 进入课程走 stucoursemiddle，落到 mooc2-ans 的 stu 页，取隐藏字段
   enc / t / workEnc。
3. 作业列表在 mooc1 的 /mooc2/work/list，参数必须齐：
   courseId、classId、cpi、ut=s、t、stuenc=<stu页enc>、enc=<workEnc>，
   缺 enc=workEnc 会返回「无权限的操作！」。
4. 列表条目是 <li onclick="goTask(this);" data="<详情URL>"
   aria-label="标题 ; 状态">；同一 workId 会有 task 行和 eval-list（互评）
   两行，按 workId 去重、以 task 行为准。
5. 列表页不显示截止时间；详情页（task 链接跳转到 /work/view）正文有
   「作答时间: MM-DD HH:MM 至 MM-DD HH:MM」，截止取结束时刻，年份按
   当前日期就近推断；同页还有「满分: N」。
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta

import requests

# —— 接口常量区（校准点） ——
COURSE_LIST_URL = "https://mooc1-2.chaoxing.com/mooc-ans/visit/courselistdata"
COURSE_ENTER_URL = "https://mooc1-2.chaoxing.com/mooc-ans/visit/stucoursemiddle"
WORK_LIST_URL = "https://mooc1.chaoxing.com/mooc2/work/list"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36")

# 列表页状态文案 -> 工具内部状态
STATUS_MAP = {
    "未交": "未交",
    "待批阅": "待批阅",
    "已完成": "已完成",
    "待互评": "待批阅",   # 仅互评行出现时：本人已交，等互评
    "已互评": "已完成",
}

_COURSE_HEAD_RE = re.compile(
    r'courseId="(\d+)"\s+clazzId="(\d+)"\s+personId="(\d+)"')
_COURSE_NAME_RE = re.compile(r'course-name[^>]*title="([^"]+)"')
_WORK_ITEM_RE = re.compile(
    r'<li onclick="goTask\(this\);" data="([^"]+)"[^>]*aria-label="([^"]*)"')
_WORK_ID_RE = re.compile(r'workId=(\d+)')
_TIME_RANGE_RE = re.compile(
    r"作答时间[:：]?\s*(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{2})"
    r"\s*至\s*(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{2})")
_TIME_RANGE_FULL_RE = re.compile(
    r"作答时间[:：]?\s*(\d{4})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{2})"
    r"\s*至\s*(\d{4})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{2})")
_MAX_SCORE_RE = re.compile(r"满分[:：]?\s*(\d+(?:\.\d+)?)")


class SessionExpired(Exception):
    """会话失效：需要用户重新扫码登录。"""


def _hidden(html: str, field: str) -> str | None:
    m = re.search(r'id="%s"[^>]*value="([^"]*)"' % re.escape(field), html)
    return m.group(1) if m else None


def _infer_year(month: int, day: int, hour: int, minute: int,
                now: datetime) -> datetime:
    """作答时间不带年份：取离今天最近的那个年份。"""
    cand = datetime(now.year, month, day, hour, minute)
    if cand > now + timedelta(days=180):
        cand = cand.replace(year=now.year - 1)
    elif cand < now - timedelta(days=270):
        cand = cand.replace(year=now.year + 1)
    return cand


class ChaoxingClient:
    def __init__(self, cookie: str, throttle: float = 1.0):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA})
        # Cookie 种进 cookie jar（域级），让各子域能累积自己的会话 Cookie
        for part in (cookie or "").split(";"):
            part = part.strip()
            if "=" in part:
                k, v = part.split("=", 1)
                self.session.cookies.set(k.strip(), v.strip(),
                                         domain=".chaoxing.com")
        self.throttle = max(float(throttle), 1.0)  # 节流下限 1 秒
        self._last = 0.0

    # —— 基础请求 ——
    def _get(self, url: str, **kw) -> requests.Response:
        last_exc = None
        for attempt in range(2):
            wait = self.throttle - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            try:
                resp = self.session.get(url, timeout=60, **kw)
            except requests.exceptions.Timeout as exc:
                last_exc = exc
                self._last = time.time()
                if attempt == 0:
                    time.sleep(5)
                    continue
                raise
            self._last = time.time()
            if "passport2.chaoxing.com" in resp.url:
                raise SessionExpired("被重定向到登录页，会话已失效")
            return resp
        raise last_exc  # pragma: no cover

    def probe(self) -> bool:
        """探测会话是否有效（只读）：能解析出课程即有效。"""
        try:
            return len(self.list_courses()) > 0
        except SessionExpired:
            return False

    # —— 课程 ——
    def list_courses(self) -> list[dict]:
        """返回全部课程 [{course_id, class_id, cpi, name, ended}]。"""
        resp = self._get(COURSE_LIST_URL, params={
            "courseType": 1, "courseFolderId": 0, "courseFolderSize": 0,
        })
        html = resp.text
        courses = []
        for block in re.split(r'<li class="course clearfix"', html)[1:]:
            head = _COURSE_HEAD_RE.search(block)
            name_m = _COURSE_NAME_RE.search(block)
            if not head or not name_m:
                continue
            cid, clz, cpi = head.groups()
            courses.append({
                "course_id": cid,
                "class_id": clz,
                "cpi": cpi,
                "name": name_m.group(1).strip(),
                "ended": "课程已结束" in block,
            })
        if not courses:
            if "登录" in html or "passport" in resp.url:
                raise SessionExpired("课程列表未返回课程，可能已退出登录")
            raise RuntimeError("课程列表解析为空，页面结构可能已变化")
        return courses

    # —— 作业 ——
    def _enter_course(self, course: dict) -> tuple[str, dict]:
        """进入课程 stu 页，返回 (stu页URL, 隐藏字段 dict)。"""
        resp = self._get(COURSE_ENTER_URL, params={
            "courseid": course["course_id"], "clazzid": course["class_id"],
            "vc": 1, "cpi": course["cpi"], "ismooc2": 1, "v": 2,
        })
        fields = {f: _hidden(resp.text, f)
                  for f in ("enc", "t", "workEnc")}
        if not fields["enc"] or not fields["workEnc"]:
            raise RuntimeError(f"课程 {course['name']} 入口页缺少 enc/workEnc")
        return resp.url, fields

    def _fetch_deadline(self, detail_url: str, referer: str,
                        now: datetime) -> tuple[datetime | None, float | None]:
        """进作业详情页取截止时间（作答时间结束时刻）与满分。"""
        try:
            resp = self._get(detail_url, headers={"Referer": referer})
        except requests.RequestException:
            return None, None
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", resp.text))
        deadline = None
        m = _TIME_RANGE_FULL_RE.search(text)
        if m:
            g = [int(x) for x in m.groups()]
            deadline = datetime(g[5], g[6], g[7], g[8], g[9])
        else:
            m = _TIME_RANGE_RE.search(text)
            if m:
                g = [int(x) for x in m.groups()]
                deadline = _infer_year(g[4], g[5], g[6], g[7], now)
        max_score = None
        ms = _MAX_SCORE_RE.search(text)
        if ms:
            max_score = float(ms.group(1))
            if max_score == int(max_score):
                max_score = int(max_score)
        return deadline, max_score

    def list_homework(self, course: dict) -> list[dict]:
        """单门课的作业列表；未交作业会逐份进详情页补截止时间。"""
        stu_url, f = self._enter_course(course)
        resp = self._get(WORK_LIST_URL, params={
            "courseId": course["course_id"], "classId": course["class_id"],
            "cpi": course["cpi"], "ut": "s",
            "t": f["t"], "stuenc": f["enc"], "enc": f["workEnc"],
        }, headers={"Referer": stu_url})
        html = resp.text
        if "无权限" in html:
            raise RuntimeError(f"课程 {course['name']} 作业列表返回无权限")

        # 按 workId 去重：task 行优先于 eval-list（互评）行
        by_work: dict[str, dict] = {}
        for url, label in _WORK_ITEM_RE.findall(html):
            wid_m = _WORK_ID_RE.search(url)
            if not wid_m:
                continue
            wid = wid_m.group(1)
            parts = [p.strip() for p in label.split(";")]
            title = parts[0] if parts else ""
            raw_status = parts[1] if len(parts) > 1 else ""
            status = STATUS_MAP.get(raw_status)
            if status is None:
                continue
            is_task_row = "/work/task?" in url
            old = by_work.get(wid)
            if old and (old["_task_row"] or not is_task_row):
                continue
            by_work[wid] = {
                "key": f"{course['course_id']}|{wid}",
                "course": course["name"],
                "title": title,
                "status": status,
                "deadline": None,
                "score": None,
                "max_score": None,
                "_detail_url": url,
                "_task_row": is_task_row,
            }

        now = datetime.now()
        items = []
        for item in by_work.values():
            if item["status"] == "未交":
                deadline, max_score = self._fetch_deadline(
                    item["_detail_url"], resp.url, now)
                item["deadline"] = deadline
                item["max_score"] = max_score
            del item["_detail_url"], item["_task_row"]
            items.append(item)
        return items

    def fetch_all(self) -> dict[str, dict]:
        """全量巡检：所有未结束课程的全部作业，返回 key -> item。

        单门课失败只跳过并打印警告，不中断整体巡检；全部失败才抛错。
        """
        all_items: dict[str, dict] = {}
        failures = 0
        courses = self.list_courses()
        active = [c for c in courses if not c["ended"]]
        for course in active:
            try:
                for item in self.list_homework(course):
                    all_items[item["key"]] = item
            except SessionExpired:
                raise
            except Exception as exc:
                failures += 1
                print(f"[警告] 课程 {course['name']} 巡检失败，已跳过：{exc}")
        if failures and failures == len(active):
            raise RuntimeError("全部课程巡检失败")
        return all_items
