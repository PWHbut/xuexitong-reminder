"""把巡检结果渲染成手机友好的静态看板网页（单文件、零依赖）。

由 GitHub Actions 每次巡检后重新生成并发布到 GitHub Pages：
- 待提交作业按紧迫度排序，带实时倒计时（页面内 JS 每分钟刷新）；
- 已逾期红色、24 小时内橙色、3 天内黄色；
- 待批阅/已完成折叠展示，带分数（若有）；
- 顶部搜索框可按课程/作业名过滤；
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


def render_board_html(items: dict[str, dict], now: datetime) -> str:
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
<meta name="apple-mobile-web-app-title" content="作业看板">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>📚</text></svg>">
<title>学习通作业看板</title>
<style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
:root {{ --bg:#f5f6fa; --card:#fff; --text:#1c2333; --sub:#6b7280; --line:#e5e7eb;
  --red:#e5484d; --red-bg:#fdecec; --amber:#d97706; --amber-bg:#fdf3e3;
  --yellow:#a16207; --yellow-bg:#fef9e2; --green:#16a34a; --accent:#4f7cff; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#12141a; --card:#1d2027; --text:#eceef2;
  --sub:#9aa1ad; --line:#2c2f36; --red-bg:#3a2326; --amber-bg:#38301f; --yellow-bg:#35321d; }} }}
body {{ font-family: -apple-system, "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
  background: var(--bg); color: var(--text); padding: 16px 14px 40px; max-width: 640px; margin: 0 auto; }}
header h1 {{ font-size: 22px; }}
header .upd {{ color: var(--sub); font-size: 13px; margin-top: 4px; }}
.stats {{ display: flex; gap: 8px; margin: 14px 0; }}
.stat {{ flex: 1; background: var(--card); border: 1px solid var(--line); border-radius: 12px;
  padding: 10px 0; text-align: center; }}
.stat b {{ display: block; font-size: 20px; }}
.stat span {{ font-size: 12px; color: var(--sub); }}
.stat.danger b {{ color: var(--red); }}
.stat.warn b {{ color: var(--amber); }}
#q {{ width: 100%; padding: 11px 14px; border: 1px solid var(--line); border-radius: 12px;
  background: var(--card); color: var(--text); font-size: 15px; margin-bottom: 14px; }}
h2 {{ font-size: 16px; margin: 18px 0 10px; }}
.card {{ background: var(--card); border: 1px solid var(--line); border-left: 5px solid var(--green);
  border-radius: 12px; padding: 12px 14px; margin-bottom: 10px; }}
.card.overdue {{ border-left-color: var(--red); background: var(--red-bg); }}
.card.urgent {{ border-left-color: var(--red); }}
.card.soon {{ border-left-color: var(--amber); background: var(--amber-bg); }}
.card.near {{ border-left-color: var(--yellow); }}
.card-top {{ display: flex; justify-content: space-between; font-size: 13px; color: var(--sub); }}
.card h3 {{ font-size: 16px; margin: 5px 0 7px; font-weight: 600; }}
.card .meta {{ display: flex; justify-content: space-between; font-size: 13px; color: var(--sub); }}
.card .cd {{ font-weight: 700; color: var(--text); }}
.card.overdue .cd {{ color: var(--red); }}
.card.urgent .cd {{ color: var(--red); }}
.card.soon .cd {{ color: var(--amber); }}
.empty {{ color: var(--sub); padding: 12px 0; }}
details {{ background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 10px 14px; }}
details summary {{ cursor: pointer; font-size: 15px; padding: 4px 0; }}
details ul {{ list-style: none; margin-top: 8px; }}
details li {{ padding: 7px 0; border-top: 1px solid var(--line); font-size: 14px; }}
.badge {{ display: inline-block; font-size: 11px; padding: 1px 7px; border-radius: 99px;
  background: var(--bg); border: 1px solid var(--line); color: var(--sub); }}
footer {{ color: var(--sub); font-size: 12px; text-align: center; margin-top: 26px; line-height: 1.7; }}
.hidden {{ display: none !important; }}
</style>
</head>
<body>
<header>
  <h1>📚 学习通作业看板</h1>
  <p class="upd">更新于 {updated}（每天 08:00 / 20:00 自动巡检更新）</p>
</header>
<section class="stats">
  <div class="stat"><b>{len(todo)}</b><span>待提交</span></div>
  <div class="stat danger"><b>{n_overdue}</b><span>已逾期</span></div>
  <div class="stat warn"><b>{n_24h}</b><span>24 小时内截止</span></div>
</section>
<input id="q" type="search" placeholder="搜索课程或作业…">
<h2>待提交</h2>
<div id="todo">
{todo_html}
</div>
<h2>其他作业</h2>
<details>
  <summary>待批阅 / 已完成（{len(others)} 项）</summary>
  <ul id="others">
{others_html}
  </ul>
</details>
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
