#!/usr/bin/env python3
"""学习通作业强提醒工具 —— 入口。

用法：
  python run.py demo            离线演示提醒引擎（不联网、无需配置）
  python run.py status          查看配置状态（不显示任何凭据内容）
  python run.py status --probe  探测学习通会话是否有效
  python run.py check           执行一次巡检并发送提醒
  python run.py check --dry-run 巡检但不真发、不落盘
  python run.py board           查看最近一次快照的未交作业看板
  python run.py webboard        联网巡检并生成看板网页 docs/index.html
"""
import sys

from xxt_reminder.cli import run_board, run_check, run_demo, run_status, run_webboard
from xxt_reminder.config import Config


def main() -> int:
    args = sys.argv[1:]
    cmd = args[0] if args else "demo"
    cfg = Config.from_env()
    if cmd == "demo":
        return run_demo()
    if cmd == "status":
        return run_status(cfg, probe="--probe" in args)
    if cmd == "check":
        return run_check(cfg, dry_run="--dry-run" in args)
    if cmd == "board":
        return run_board(cfg)
    if cmd == "webboard":
        return run_webboard(cfg)
    print(__doc__)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
