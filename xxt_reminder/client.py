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
# —— 扩展板块接口（2026-12-07 探针校准） ——
# 标签页真实参数在 stu 页隐藏字段里：moduleMap 的 tagenc 实为 oldenc，
# 并需 openc；mooc1Domain = https://mooc1.chaoxing.com（路径直接拼在其后）。
EXAM_URL = "https://mooc1.chaoxing.com/exam/test"
STATISTICS_URL = "https://mooc1.chaoxing.com/moocAnalysis/statistics-std"
GROUPTOPIC_URL = "https://mooc1.chaoxing.com/bbscircle/grouptopic"
NOTICES_URL = "https://mooc2-ans.chaoxing.com/mooc2-ans/mycourse/coursenotices"
CHAPTERS_URL = "https://mooc2-ans.chaoxing.com/mooc2-ans/mycourse/studentcourse"
DATALIST_URL = "https://mooc2-ans.chaoxing.com/mooc2-ans/coursedata/stu-datalist"
# 资料文件凭 objectId 走 ananas 下载（ChaoXingDownload 类项目的通行做法）
FILE_DOWNLOAD_URL = "https://d0.ananas.chaoxing.com/download/{object_id}"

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


_EXAM_ITEM_RE = re.compile(
    r"(.*?)\s*考试时间[:：]\s*(\d{4}-\d{1,2}-\d{1,2}\s+\d{1,2}:\d{2})"
    r"\s*至\s*(\d{4}-\d{1,2}-\d{1,2}\s+\d{1,2}:\d{2})"
    r"[\s\S]{0,120}?考试状态[:：]\s*(\S{2,6})")


def _text_of(html_text: str) -> str:
    """HTML 转纯文本（去脚本/样式/标签，合并空白）。"""
    text = re.sub(r"<script[\s\S]*?</script>", " ", html_text or "")
    text = re.sub(r"<style[\s\S]*?</style>", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _parse_datalist(html_text: str) -> list[dict]:
    """解析资料页（stu-datalist）的根目录条目。

    行结构（探针校准）：<ul class="dataBody_td" dataName=".." type="mp4|afolder"
    objectId=".." isdown="1" ...>，内含单元格 li 依次为 勾选/图标/文件名/大小/
    创建者/创建日期。文件夹 type=afolder 且无 objectId；文件凭 objectId
    拼 ananas 下载链接。
    """
    entries = []
    for attrs, inner in re.findall(
            r'<ul[^>]*class="dataBody_td"([^>]*)>([\s\S]*?)</ul>', html_text):
        def attr(name):
            m = re.search(name + r'="([^"]*)"', attrs)
            return m.group(1) if m else ""
        name = attr("dataName").strip()
        if not name:
            continue
        cells = [_text_of(c) for c in
                 re.findall(r"<li[^>]*>([\s\S]*?)</li>", inner)]
        cells = [c for c in cells if c]
        # 单元格顺序为 文件名/大小/创建者/创建日期；文件名也可能只在属性里，
        # 此时 cells 从大小开始，按首格是否等于文件名决定偏移。
        off = 1 if cells and cells[0] == name else 0
        ftype = attr("type")
        object_id = attr("objectId")
        is_folder = ftype == "afolder"
        url = None
        if object_id and attr("isdown") != "0" and not is_folder:
            url = FILE_DOWNLOAD_URL.format(object_id=object_id)
        entries.append({
            "name": name,
            "type": ftype,
            "is_folder": is_folder,
            "size": cells[off] if len(cells) > off else None,
            "creator": cells[off + 1] if len(cells) > off + 1 else None,
            "date": cells[off + 2] if len(cells) > off + 2 else None,
            "url": url,
        })
        if len(entries) >= 80:
            break
    return entries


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
                  for f in ("enc", "t", "workEnc", "oldenc", "openc")}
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

    def list_homework(self, course: dict, stu_url: str = None,
                      f: dict = None) -> list[dict]:
        """单门课的作业列表；未交作业会逐份进详情页补截止时间。

        stu_url/f 可传入 _enter_course 的结果以便与扩展板块复用同一次进入。
        """
        if stu_url is None or f is None:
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

    # —— 扩展板块（考试/通知/成绩/章节/讨论/资料） ——
    # 全部只读、best-effort：单个板块失败只返回空，不影响其他板块与作业巡检。

    def _stu_q(self, course: dict, f: dict) -> dict:
        """mooc2-ans 子页通用参数（stu 页原始 query：小写 courseid/clazzid）。"""
        return {"courseid": course["course_id"], "clazzid": course["class_id"],
                "cpi": course["cpi"], "enc": f["enc"], "t": f["t"],
                "v": 2, "pageHeader": -1, "hideHead": 0}

    def _old_q(self, course: dict, f: dict) -> dict:
        """mooc1 老页通用参数（moduleMap 模板：enc 实为 stu 页的 oldenc）。"""
        return {"courseId": course["course_id"],
                "classId": course["class_id"], "ut": "s",
                "cpi": course["cpi"], "openc": f.get("openc") or "",
                "enc": f.get("oldenc") or ""}

    def _fetch_exams(self, course: dict, stu_url: str, f: dict) -> list[dict]:
        resp = self._get(EXAM_URL, params=self._old_q(course, f),
                         headers={"Referer": stu_url})
        body = resp.text
        text = _text_of(body)
        if ("暂无内容" in text or "长时间没有操作" in text
                or "没有此页面访问权限" in text):
            return []
        # 条目在 #CyList 的 li 内（探针校准），文本形如：
        # 「标题 考试时间：Y-m-d H:M 至 Y-m-d H:M 考试条件：… 考试状态：已完成」
        exams, seen = [], set()

        def _add(m, whole: str):
            title = re.sub(r"\s+", " ", m.group(1)).strip(" ·|-—")
            # 整页兜底扫描时标题前会混入筛选标签（…待做/已完成/待批阅/已过期），
            # 从最后一个筛选词之后截取真正的考试名
            if "已过期" in title:
                title = title.rsplit("已过期", 1)[-1].strip(" ·|-—")
            if len(title) > 60:
                title = title[-60:]
            if not title:
                return
            key = (title, m.group(2))
            if key in seen:
                return
            seen.add(key)
            score = None
            sm = re.search(r"(?:成绩|得分)[:：]?\s*(\d+(?:\.\d+)?)", whole)
            if sm:
                score = float(sm.group(1))
            exams.append({"title": title, "status": m.group(4),
                          "start": m.group(2), "end": m.group(3),
                          "score": score})

        region = body
        cm = re.search(r'id="CyList"', body)
        if cm:
            region = body[cm.start():]
        for block in re.findall(r"<li[^>]*>[\s\S]*?</li>", region):
            t = _text_of(block)
            em = _EXAM_ITEM_RE.search(t)
            if em:
                _add(em, t)
        if not exams:  # 兜底：整页文本扫描
            for em in _EXAM_ITEM_RE.finditer(text):
                _add(em, text[max(0, em.start() - 100):em.end() + 100])
        return exams

    def _fetch_notices(self, course: dict, stu_url: str, f: dict) -> list[dict]:
        resp = self._get(NOTICES_URL, params={
            "courseId": course["course_id"], "clazzId": course["class_id"],
            "cpi": course["cpi"]}, headers={"Referer": stu_url})
        text = _text_of(resp.text)
        if not text or "班级不存在" in text:
            return []
        body = re.sub(r"^课程须知\s*", "", text)
        body = re.sub(r"我已阅读.*$", "", body).strip()
        if not body:
            return []
        return [{"title": "课程须知", "body": body[:400]}]

    def _fetch_statistics(self, course: dict, stu_url: str,
                          f: dict) -> dict:
        resp = self._get(STATISTICS_URL, params=self._old_q(course, f),
                         headers={"Referer": stu_url})
        text = _text_of(resp.text)
        components = []
        for name, weight, score in re.findall(
                r"(\S{1,16}?)\s+所占权重\s*([\d.]+)%\s*我的成绩（\s*([\d.]+)\s*）",
                text):
            components.append({"name": name, "weight": float(weight),
                               "score": float(score)})
        total = None
        tm = re.search(r"综合成绩[^0-9]{0,8}([\d.]+)", text)
        if tm:
            total = float(tm.group(1))
        elif components:
            total = components[0]["score"] if len(components) == 1 else None
        return {"total": total, "components": components}

    def _fetch_chapters(self, course: dict, stu_url: str, f: dict) -> dict:
        resp = self._get(CHAPTERS_URL, params=self._stu_q(course, f),
                         headers={"Referer": stu_url})
        body = resp.text
        done = total = None
        m = re.search(r"已完成任务点:\s*<span[^>]*>(\d+)</span>\s*/\s*(\d+)",
                      body)
        if m:
            done, total = int(m.group(1)), int(m.group(2))
        chapters = [t.strip() for t in re.findall(
            r'<div class="catalog_name[^"]*"[^>]*>\s*<a[^>]*>\s*'
            r'<span title="([^"]+)"', body)]
        points = []
        starts = [mm.start() for mm in
                  re.finditer(r'<div class="chapter_item"', body)]
        for i, s0 in enumerate(starts):
            seg = body[s0:starts[i + 1] if i + 1 < len(starts) else s0 + 3000]
            tm = re.search(r'title="([^"]+)"', seg)
            if not tm:
                continue
            points.append({"title": tm.group(1).strip(),
                           "done": "已完成" in seg})
        return {"done": done, "total": total,
                "chapters": chapters, "points": points}

    def _fetch_materials(self, course: dict, stu_url: str,
                         f: dict) -> list[dict]:
        resp = self._get(DATALIST_URL, params=self._stu_q(course, f),
                         headers={"Referer": stu_url})
        return _parse_datalist(resp.text)

    def _fetch_discussions(self, course: dict, stu_url: str,
                           f: dict) -> list[dict]:
        q = self._old_q(course, f)
        q["clazzid"] = q.pop("classId")
        resp = self._get(GROUPTOPIC_URL, params=q,
                         headers={"Referer": stu_url})
        body = resp.text
        text = _text_of(body)
        if "长时间没有操作" in text or "没有此页面访问权限" in text:
            return []
        # 话题列表由前端异步加载，服务端 HTML 里通常没有话题条目；
        # 只认话题详情链接（带 topicId），避免把导航里的“讨论”误报为话题。
        topics = []
        seen = set()
        for href, title in re.findall(
                r'<a[^>]+href="([^"]+)"[^>]*>([^<]{2,90})</a>', body):
            title = title.strip()
            if not title or title in seen:
                continue
            if not re.search(r"topicId=\d+|/topic/\d+", href):
                continue
            seen.add(title)
            topics.append({"title": title})
            if len(topics) >= 10:
                break
        return topics

    def fetch_extras(self, course: dict, stu_url: str = None,
                     f: dict = None) -> dict:
        """单门课的扩展板块数据，全部 best-effort（失败返回空结构）。"""
        if stu_url is None or f is None:
            stu_url, f = self._enter_course(course)
        extras: dict = {"exams": [], "notices": [], "grades": {},
                        "chapters": {}, "discussions": [], "materials": []}
        # 成绩统计页对请求负载敏感（高负载时段会返回无分数表的降级页），
        # 放在每门课的最前面抓，尽量趁会话请求量还低时拿到。
        for key, fn in (("grades", self._fetch_statistics),
                        ("exams", self._fetch_exams),
                        ("notices", self._fetch_notices),
                        ("chapters", self._fetch_chapters),
                        ("discussions", self._fetch_discussions),
                        ("materials", self._fetch_materials)):
            try:
                extras[key] = fn(course, stu_url, f)
            except SessionExpired:
                raise
            except Exception as exc:
                print(f"[警告] 课程 {course['name']} 板块 {key} 获取失败：{exc}")
        return extras

    def fetch_all_bundles(self) -> tuple[dict[str, dict], dict[str, dict]]:
        """看板用全量抓取：每门课只进入一次，作业与扩展板块共享 stu 参数。

        返回 (作业 items, {课程名: extras})；单门课失败只跳过并打印警告。
        """
        all_items: dict[str, dict] = {}
        all_extras: dict[str, dict] = {}
        failures = 0
        courses = self.list_courses()
        active = [c for c in courses if not c["ended"]]
        for course in active:
            try:
                stu_url, f = self._enter_course(course)
                # 先抓扩展板块（尤其成绩统计，趁本课请求量还低），再抓作业
                extras = self.fetch_extras(course, stu_url, f)
                items = self.list_homework(course, stu_url, f)
                for item in items:
                    all_items[item["key"]] = item
                grades = extras.setdefault("grades", {})
                grades["graded"] = sum(
                    1 for it in items if it["status"] == "已完成")
                grades["pending_review"] = sum(
                    1 for it in items if it["status"] == "待批阅")
                grades["unsubmitted"] = sum(
                    1 for it in items if it["status"] == "未交")
                all_extras[course["name"]] = extras
            except SessionExpired:
                raise
            except Exception as exc:
                failures += 1
                print(f"[警告] 课程 {course['name']} 抓取失败，已跳过：{exc}")
        if failures and failures == len(active):
            raise RuntimeError("全部课程抓取失败")
        return all_items, all_extras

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
