"""把巡检结果渲染成手机友好的综合学习看板网页（单文件、零依赖）。

由 GitHub Actions 每次巡检后重新生成并发布到 GitHub Pages。板块：
总览（统计 + 近期考试 + 课程通知）/ 作业 / 考试 / 通知 / 成绩 / 章节 /
资料 / 讨论。扩展板块均为只读 best-effort 数据：某门课某板块拿不到时
该处显示“暂无数据”，不影响其他板块。
- 待提交作业按紧迫度排序，带实时倒计时（页面内 JS 每分钟刷新）；
- 顶部搜索框可按课程/作业/文件名过滤；
- 支持深色模式与“添加到主屏幕”（类 App 图标全屏打开）。
只读展示，不含任何账号凭据信息。
"""
from __future__ import annotations

import html
from datetime import datetime, timedelta

STATUS_UNSUBMITTED = "未交"


def _esc(s) -> str:
    return html.escape(str(s or ""))


def _countdown_text(deadline: datetime | None, now: datetime) -> tuple[str, str]:
    """返回 (紧迫等级 class, 倒计时文案)。"""
    if deadline is None:
        return "none", "无截止时间"
    delta = deadline - now
    secs = delta.total_seconds()
    if secs < 0:
        days = int(-secs // 86400)
        hours = int((-secs % 86400) // 3600)
        if days >= 1:
            return "overdue", f"已逾期 {days} 天 {hours} 小时"
        if hours >= 1:
            return "overdue", f"已逾期 {hours} 小时"
        return "overdue", f"已逾期 {int(-secs // 60)} 分钟"
    days = int(secs // 86400)
    hours = int((secs % 86400) // 3600)
    mins = int((secs % 3600) // 60)
    if secs <= 4 * 3600:
        return "urgent", f"只剩 {hours} 小时 {mins} 分"
    if secs <= 24 * 3600:
        return "soon", f"还剩 {hours} 小时 {mins} 分"
    if secs <= 3 * 86400:
        return "near", f"还剩 {days} 天 {hours} 小时"
    return "ok", f"还剩 {days} 天"


def _fmt_dt(dt: datetime | None) -> str:
    if dt is None:
        return "—"
    return dt.strftime("%m月%d日 %H:%M")


def _parse_dt(s) -> datetime | None:
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(str(s).strip(), fmt)
        except (ValueError, TypeError):
            continue
    return None


def _fmt_num(v) -> str:
    if v is None:
        return "—"
    f = float(v)
    return str(int(f)) if f == int(f) else f"{f:.2f}".rstrip("0").rstrip(".")


def render_board_html(items: dict[str, dict], now: datetime,
                      extras: dict[str, dict] | None = None) -> str:
    extras = extras or {}
    todo, others = [], []
    for it in items.values():
        (todo if it.get("status") == STATUS_UNSUBMITTED else others).append(it)
    todo.sort(key=lambda it: (it.get("deadline") is None,
                              it.get("deadline") or datetime.max))
    others.sort(key=lambda it: (it.get("course") or "",
                                it.get("deadline") or datetime.max))

    n_overdue = sum(1 for it in todo
                    if it.get("deadline") and it["deadline"] < now)
    n_24h = sum(1 for it in todo if it.get("deadline")
                and now <= it["deadline"] <= now + timedelta(hours=24))

    def todo_card(it) -> str:
        dl = it.get("deadline")
        cls, cd = _countdown_text(dl, now)
        epoch = int(dl.timestamp() * 1000) if dl else ""
        score = it.get("max_score")
        score_txt = f"<span class='score'>满分 {_esc(score)}</span>" if score else ""
        return f"""<article class="card {cls}" data-search="{_esc(it.get('course'))} {_esc(it.get('title'))}">
  <div class="card-top"><span class="course">{_esc(it.get('course'))}</span>{score_txt}</div>
  <h3>{_esc(it.get('title'))}</h3>
  <div class="meta"><span>截止 {_fmt_dt(dl)}</span><span class="cd" data-dl="{epoch}">{cd}</span></div>
</article>"""

    def other_row(it) -> str:
        st = it.get("status") or ""
        score = it.get("score")
        badge = "待批阅" if st == "待批阅" else "已完成"
        score_txt = f" · {_esc(score)} 分" if score not in (None, "") else ""
        return (f"<li data-search=\"{_esc(it.get('course'))} {_esc(it.get('title'))}\">"
                f"<span class='badge'>{badge}</span> "
                f"{_esc(it.get('course'))}《{_esc(it.get('title'))}》{score_txt}</li>")

    todo_html = "\n".join(todo_card(it) for it in todo) or \
        "<p class='empty'>✅ 没有未交作业，全部搞定。</p>"
    others_html = "\n".join(other_row(it) for it in others)

    # —— 扩展板块数据整理 ——
    all_exams = []       # (course, exam)
    all_notices = []     # (course, notice)
    for cname, ex in extras.items():
        for e in ex.get("exams") or []:
            all_exams.append((cname, e))
        for n in ex.get("notices") or []:
            all_notices.append((cname, n))

    def exam_sort_key(pair):
        _, e = pair
        start = _parse_dt(e.get("start")) or _parse_dt(e.get("end"))
        active = e.get("status") in ("待做", "进行中", "未开始")
        return (0 if active else 1, start or datetime.max)

    all_exams.sort(key=exam_sort_key)

    def exam_card(cname, e) -> str:
        st = e.get("status") or ""
        cls = {"待做": "urgent", "进行中": "urgent", "未开始": "soon",
               "已过期": "overdue"}.get(st, "")
        start, end = _parse_dt(e.get("start")), _parse_dt(e.get("end"))
        when = ""
        if start or end:
            when = f"{_fmt_dt(start)} 至 {_fmt_dt(end)}"
        score_txt = (f"<span class='score'>成绩 {_fmt_num(e.get('score'))}</span>"
                     if e.get("score") is not None else "")
        return f"""<article class="card {cls}" data-search="{_esc(cname)} {_esc(e.get('title'))}">
  <div class="card-top"><span class="course">{_esc(cname)}</span>{score_txt}</div>
  <h3>{_esc(e.get('title'))}</h3>
  <div class="meta"><span>{_esc(when)}</span><span class="badge st">{_esc(st)}</span></div>
</article>"""

    exams_html = "\n".join(exam_card(c, e) for c, e in all_exams)
    overview_exams = "\n".join(exam_card(c, e) for c, e in all_exams[:5])

    def notice_card(cname, n, full=False) -> str:
        body = n.get("body") or ""
        if not full and len(body) > 140:
            body = body[:140] + "…"
        return f"""<article class="card note" data-search="{_esc(cname)} {_esc(n.get('title'))}">
  <div class="card-top"><span class="course">{_esc(cname)}</span></div>
  <h3>{_esc(n.get('title'))}</h3>
  <p class="body">{_esc(body)}</p>
</article>"""

    overview_notices = "\n".join(
        notice_card(c, n) for c, n in all_notices[:5])
    notices_html = "\n".join(
        notice_card(c, n, full=True) for c, n in all_notices)

    # —— 成绩 ——
    grade_rows = []
    for cname in sorted(extras):
        g = extras[cname].get("grades") or {}
        total, comps = g.get("total"), g.get("components") or []
        graded = g.get("graded") or 0
        pending = g.get("pending_review") or 0
        if total is None and not comps and not graded and not pending:
            continue
        comp_txt = " · ".join(
            f"{_esc(c['name'])} {_fmt_num(c['score'])}（权重 {_fmt_num(c['weight'])}%）"
            for c in comps)
        total_txt = (f"<b class='gtotal'>{_fmt_num(total)}</b>"
                     if total is not None else "<b class='gtotal dim'>—</b>")
        grade_rows.append(
            f"<div class='grow' data-search=\"{_esc(cname)}\">"
            f"<div class='gmain'><span class='gcourse'>{_esc(cname)}</span>"
            f"{total_txt}</div>"
            f"<div class='gsub'>{comp_txt}</div>"
            f"<div class='gsub'>作业已批阅 {graded} · 待批阅 {pending} · "
            f"未交 {g.get('unsubmitted') or 0}</div></div>")
    grades_html = "\n".join(grade_rows)

    # —— 章节 ——
    chapter_blocks = []
    for cname in sorted(extras):
        ch = extras[cname].get("chapters") or {}
        total = ch.get("total")
        if not total:
            continue
        done = ch.get("done") or 0
        pct = round(done * 100 / total) if total else 0
        titles = ch.get("chapters") or []
        title_html = "".join(
            f"<li>{_esc(t)}</li>" for t in titles[:30])
        more = (f"<li class='dim'>…共 {len(titles)} 章</li>"
                if len(titles) > 30 else "")
        chapter_blocks.append(
            f"<div class='cblock' data-search=\"{_esc(cname)}\">"
            f"<div class='chead'><span class='gcourse'>{_esc(cname)}</span>"
            f"<span class='cprog'>任务点 {done}/{total} · {pct}%</span></div>"
            f"<div class='bar'><div class='barin' style='width:{pct}%'></div></div>"
            f"<ul class='clist'>{title_html}{more}</ul></div>")
    chapters_html = "\n".join(chapter_blocks)

    # —— 资料 ——
    material_blocks = []
    n_files_total = 0
    for cname in sorted(extras):
        mats = extras[cname].get("materials") or []
        if not mats:
            continue
        n_files_total += sum(1 for m in mats if not m.get("is_folder"))
        rows = []
        for m in mats[:40]:
            icon = "📁" if m.get("is_folder") else "📄"
            name = _esc(m.get("name"))
            if m.get("url"):
                name = (f"<a href=\"{_esc(m['url'])}\" target=\"_blank\" "
                        f"rel=\"noopener\">{name}</a>")
            meta = " · ".join(x for x in (
                _esc(m.get("size")) if m.get("size") not in (None, "", "-") else "",
                _esc(m.get("date")) if m.get("date") else "") if x)
            badge = (f"<span class='badge'>{_esc(m.get('type'))}</span>"
                     if m.get("type") and not m.get("is_folder") else "")
            rows.append(
                f"<li data-search=\"{_esc(cname)} {_esc(m.get('name'))}\">"
                f"{icon} {name} {badge}"
                f"<span class='dim'>{(' · ' + meta) if meta else ''}</span></li>")
        more = (f"<li class='dim'>…共 {len(mats)} 项，仅显示前 40 项</li>"
                if len(mats) > 40 else "")
        material_blocks.append(
            f"<details class='block'><summary>{_esc(cname)}"
            f"（{len(mats)} 项）</summary><ul>{''.join(rows)}{more}</ul></details>")
    materials_html = "\n".join(material_blocks)

    # —— 讨论 ——
    discussion_blocks = []
    for cname in sorted(extras):
        topics = extras[cname].get("discussions") or []
        if not topics:
            continue
        rows = "".join(
            f"<li data-search=\"{_esc(cname)} {_esc(t.get('title'))}\">"
            f"💬 {_esc(t.get('title'))}</li>" for t in topics[:10])
        discussion_blocks.append(
            f"<details class='block'><summary>{_esc(cname)}"
            f"（{len(topics)} 个话题）</summary><ul>{rows}</ul></details>")
    discussions_html = "\n".join(discussion_blocks)

    def section_empty(has: bool) -> str:
        return "" if has else "<p class='empty'>暂无数据</p>"

    updated = now.strftime("%Y-%m-%d %H:%M")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#4f7cff">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="apple-mobile-web-app-title" content="学习看板">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>📚</text></svg>">
<title>学习通综合看板</title>
<style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
:root {{ --bg:#f5f6fa; --card:#fff; --text:#1c2333; --sub:#6b7280; --line:#e5e7eb;
  --red:#e5484d; --red-bg:#fdecec; --amber:#d97706; --amber-bg:#fdf3e3;
  --yellow:#a16207; --yellow-bg:#fef9e2; --green:#16a34a; --accent:#4f7cff; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#12141a; --card:#1d2027; --text:#eceef2;
  --sub:#9aa1ad; --line:#2c2f36; --red-bg:#3a2326; --amber-bg:#38301f; --yellow-bg:#35321d; }} }}
html {{ scroll-behavior: smooth; }}
body {{ font-family: -apple-system, "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
  background: var(--bg); color: var(--text); padding: 16px 14px 40px; max-width: 640px; margin: 0 auto; }}
header h1 {{ font-size: 22px; }}
header .upd {{ color: var(--sub); font-size: 13px; margin-top: 4px; }}
nav {{ position: sticky; top: 0; z-index: 9; display: flex; gap: 6px; overflow-x: auto;
  padding: 10px 0; background: var(--bg); scrollbar-width: none; }}
nav::-webkit-scrollbar {{ display: none; }}
nav a {{ flex: 0 0 auto; text-decoration: none; color: var(--text); font-size: 14px;
  background: var(--card); border: 1px solid var(--line); border-radius: 99px; padding: 6px 13px; }}
nav a:active {{ border-color: var(--accent); color: var(--accent); }}
.stats {{ display: flex; gap: 8px; margin: 6px 0 14px; }}
.stat {{ flex: 1; background: var(--card); border: 1px solid var(--line); border-radius: 12px;
  padding: 10px 0; text-align: center; }}
.stat b {{ display: block; font-size: 20px; }}
.stat span {{ font-size: 12px; color: var(--sub); }}
.stat.danger b {{ color: var(--red); }}
.stat.warn b {{ color: var(--amber); }}
#q {{ width: 100%; padding: 11px 14px; border: 1px solid var(--line); border-radius: 12px;
  background: var(--card); color: var(--text); font-size: 15px; margin-bottom: 6px; }}
h2 {{ font-size: 16px; margin: 22px 0 10px; scroll-margin-top: 64px; }}
h2.subh {{ font-size: 14px; margin: 14px 0 8px; color: var(--sub); }}
h2 .sub {{ font-size: 12px; color: var(--sub); font-weight: 400; }}
.card {{ background: var(--card); border: 1px solid var(--line); border-left: 5px solid var(--green);
  border-radius: 12px; padding: 12px 14px; margin-bottom: 10px; }}
.card.overdue {{ border-left-color: var(--red); background: var(--red-bg); }}
.card.urgent {{ border-left-color: var(--red); }}
.card.soon {{ border-left-color: var(--amber); background: var(--amber-bg); }}
.card.near {{ border-left-color: var(--yellow); }}
.card.note {{ border-left-color: var(--accent); }}
.card-top {{ display: flex; justify-content: space-between; font-size: 13px; color: var(--sub); }}
.card h3 {{ font-size: 16px; margin: 5px 0 7px; font-weight: 600; }}
.card .body {{ font-size: 14px; line-height: 1.65; color: var(--text); }}
.card .meta {{ display: flex; justify-content: space-between; align-items: center; font-size: 13px; color: var(--sub); }}
.card .cd {{ font-weight: 700; color: var(--text); }}
.card.overdue .cd {{ color: var(--red); }}
.card.urgent .cd {{ color: var(--red); }}
.card.soon .cd {{ color: var(--amber); }}
.empty {{ color: var(--sub); padding: 8px 0 4px; }}
details.block {{ background: var(--card); border: 1px solid var(--line); border-radius: 12px;
  padding: 10px 14px; margin-bottom: 10px; }}
details summary {{ cursor: pointer; font-size: 15px; padding: 4px 0; }}
details ul {{ list-style: none; margin-top: 8px; }}
details li {{ padding: 7px 0; border-top: 1px solid var(--line); font-size: 14px; word-break: break-all; }}
details li a {{ color: var(--accent); text-decoration: none; }}
.badge {{ display: inline-block; font-size: 11px; padding: 1px 7px; border-radius: 99px;
  background: var(--bg); border: 1px solid var(--line); color: var(--sub); }}
.badge.st {{ color: var(--text); font-weight: 600; }}
.dim {{ color: var(--sub); font-size: 12px; }}
.grow {{ background: var(--card); border: 1px solid var(--line); border-radius: 12px;
  padding: 11px 14px; margin-bottom: 10px; }}
.gmain {{ display: flex; justify-content: space-between; align-items: baseline; }}
.gcourse {{ font-size: 15px; font-weight: 600; }}
.gtotal {{ font-size: 22px; color: var(--accent); }}
.gtotal.dim {{ color: var(--sub); }}
.gsub {{ font-size: 12px; color: var(--sub); margin-top: 3px; }}
.cblock {{ background: var(--card); border: 1px solid var(--line); border-radius: 12px;
  padding: 11px 14px; margin-bottom: 10px; }}
.chead {{ display: flex; justify-content: space-between; align-items: baseline; }}
.cprog {{ font-size: 12px; color: var(--sub); }}
.bar {{ height: 8px; background: var(--line); border-radius: 99px; margin: 9px 0; overflow: hidden; }}
.barin {{ height: 100%; background: var(--green); border-radius: 99px; }}
.clist {{ list-style: none; font-size: 13px; color: var(--sub); columns: 2; column-gap: 18px; }}
.clist li {{ padding: 2px 0; break-inside: avoid; }}
footer {{ color: var(--sub); font-size: 12px; text-align: center; margin-top: 26px; line-height: 1.7; }}
.hidden {{ display: none !important; }}
</style>
</head>
<body>
<header>
  <h1>📚 学习通综合看板</h1>
  <p class="upd">更新于 {updated}（每天 08:00 / 20:00 自动巡检更新）</p>
</header>
<nav>
  <a href="#overview">总览</a><a href="#homework">作业</a><a href="#exams">考试</a>
  <a href="#notices">通知</a><a href="#grades">成绩</a><a href="#chapters">章节</a>
  <a href="#materials">资料</a><a href="#discussions">讨论</a>
</nav>
<input id="q" type="search" placeholder="搜索课程、作业或文件…">

<h2 id="overview">总览</h2>
<section class="stats">
  <div class="stat"><b>{len(todo)}</b><span>待提交作业</span></div>
  <div class="stat danger"><b>{n_overdue}</b><span>已逾期</span></div>
  <div class="stat warn"><b>{n_24h}</b><span>24 小时内截止</span></div>
  <div class="stat"><b>{n_files_total}</b><span>课件文件</span></div>
</section>
<h2 class="subh">近期考试</h2>
<div>
{overview_exams or "<p class='empty'>暂无数据</p>"}
</div>
<h2 class="subh">最新课程通知</h2>
<div>
{overview_notices or "<p class='empty'>暂无数据</p>"}
</div>

<h2 id="homework">作业</h2>
<div id="todo">
{todo_html}
</div>
<details class="block">
  <summary>待批阅 / 已完成（{len(others)} 项）</summary>
  <ul id="others">
{others_html}
  </ul>
</details>

<h2 id="exams">考试</h2>
<div>
{exams_html or "<p class='empty'>暂无数据</p>"}
</div>

<h2 id="notices">通知 <span class="sub">课程须知与公告</span></h2>
<div>
{notices_html or "<p class='empty'>暂无数据</p>"}
</div>

<h2 id="grades">成绩 <span class="sub">综合成绩与作业批阅进度</span></h2>
<div>
{grades_html or "<p class='empty'>暂无数据</p>"}
</div>

<h2 id="chapters">章节 <span class="sub">任务点完成进度</span></h2>
<div>
{chapters_html or "<p class='empty'>暂无数据</p>"}
</div>

<h2 id="materials">资料 / 课件 <span class="sub">点文件名可下载</span></h2>
<div>
{materials_html or "<p class='empty'>暂无数据</p>"}
</div>

<h2 id="discussions">讨论</h2>
<div>
{discussions_html or "<p class='empty'>暂无数据</p>"}
</div>

<footer>数据来自学习通只读巡检 · 打开页面看到的是最近一次巡检结果<br>把本页“添加到主屏幕”，就像装了一个 App</footer>
<script>
const q = document.getElementById('q');
q.addEventListener('input', () => {{
  const v = q.value.trim();
  document.querySelectorAll('[data-search]').forEach(el => {{
    el.classList.toggle('hidden', v && !el.dataset.search.includes(v));
  }});
}});
function tick() {{
  const now = Date.now();
  document.querySelectorAll('.cd[data-dl]').forEach(el => {{
    const dl = +el.dataset.dl;
    if (!dl) return;
    let s = Math.floor((dl - now) / 1000);
    const over = s < 0; if (over) s = -s;
    const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
    el.textContent = (over ? '已逾期 ' : '还剩 ') + (d >= 1 ? d + ' 天 ' + h + ' 小时' : h + ' 小时 ' + m + ' 分');
  }});
}}
tick(); setInterval(tick, 60000);
</script>
</body>
</html>
"""
