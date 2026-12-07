# 学习通作业强提醒工具

扫码登录一次，之后自动巡检所有在学课程的未交作业，越临近截止提醒越强。
按《融合版开发方案》实现的一期 MVP：融合 xuexitong-cli 的只读查询与渐进提醒、
chaoxing-assistant 的会话登录思路、moocflow 的 GitHub Actions 定时 + 插件化通知。

## 红线

- **全程只读**：代码里没有任何提交作业、保存答案、刷任务点的请求。
- **不存明文密码**：只保存扫码登录后的会话 Cookie；配置全走环境变量，
  状态输出会打码，日志不记录 Cookie 内容。
- **低频节流**：请求间隔默认 0.8 秒，只做一个温和的用户。

## 快速开始

```bash
pip install -r requirements.txt
python run.py demo     # 先离线看一遍提醒引擎效果（不联网、无需任何配置）
python -m unittest discover -s tests -v   # 跑单元测试
```

## 配置（本地运行）

1. 用学习通 App 扫码登录网页版学习通，在浏览器开发者工具
   （F12 → 网络 → 任一请求 → 请求头）复制整行 `Cookie`。
2. `cp .env.example .env`，把 Cookie 填入 `XXT_COOKIE`，
   再填一个通知通道（推荐 PushPlus：pushplus.plus 注册后拿 token）。
3. 加载配置并运行：

```bash
set -a; source .env; set +a
python run.py status --probe   # 确认会话有效
python run.py check --dry-run  # 先试跑一轮：只打印、不真发
python run.py check            # 正式巡检
python run.py board            # 查看未交作业看板
```

## 云端运行（推荐，关机也能提醒）

把本目录推到你自己的**私有** GitHub 仓库，在
Settings → Secrets 里添加 `XXT_COOKIE` 和 `PUSHPLUS_TOKEN`，
仓库自带的 Actions 工作流会每天北京时间 08:00 / 20:00 自动巡检。
注意：GitHub 对 60 天无活动的仓库会禁用定时任务，收到提示邮件后
到 Actions 页点一次启用即可。

## 提醒规则

| 阶段 | 触发 | 强度 |
|---|---|---|
| 首次提及 | 距截止 ≤ 3 天 | 普通 |
| 提醒 | 距截止 ≤ 1 天 | 普通 |
| 升级 | 距截止 ≤ 4 小时 | 强 |
| 紧急 | 距截止 ≤ 1 小时 | 强 |
| 已过期 | 过期未交（仅一次） | 强 |

另有事件提醒：新作业发布、作业出分（带分数）、作业被打回（强提醒）。
同一作业同一阶段只提醒一次；23:00–07:30 免打扰（强提醒除外）；
已交/待批阅的作业永不提醒。会话过期时巡检会明确报错并停止，
重新扫码更新 Cookie 即可。

## 结构

```
xxt_reminder/
  config.py   环境变量配置（凭据不落代码）
  client.py   只读查询核心（接口常量集中在文件顶部，改版时在此校准）
  engine.py   提醒引擎（纯逻辑，含单元测试）
  notify.py   通知通道：控制台 / PushPlus / Server酱 / 邮件
  cli.py      check / board / status / demo
.github/workflows/check.yml   云端定时巡检
```

## 待校准说明

学习通网页版接口与页面结构可能随平台更新变化，`client.py` 的课程接口
相对稳定，作业列表页的解析（状态词、截止时间正则）首次在自己账号上
使用时请先用 `check --dry-run` 核对一轮结果，必要时按注释调整解析规则。
提醒引擎、通知与调度部分与接口无关，不受影响。

## 许可与来源

本工具为原创实现，设计上参考了以下 MIT/开源项目的思路（未复制 GPL 代码）：
DanMo661/xuexitong-cli、liuhaolong16/chaoxing-assistant、
DIM0x/moocflow、xiaoxiaoguai-yyds/xuebutong-app。
