"""学习通作业强提醒工具（只读）。

融合方案实现：
- 查询核心：只读获取课程与作业截止信息（client.py）
- 提醒引擎：快照 diff + DDL 四阶段渐进提醒（engine.py）
- 通知通道：插件式多通道（notify.py）
- 调度：GitHub Actions / 本地定时（见 .github/workflows/check.yml）

红线：全程只读，不提交、不答题、不保存答案；不存明文密码，只保存会话 Cookie。
"""

__version__ = "0.1.0"
