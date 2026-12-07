"""配置：全部来自环境变量，不把任何凭据写进代码或仓库。

本地运行：复制 .env.example 为 .env 并填好后 `set -a; source .env`，
或直接在 shell 里 export。GitHub Actions 运行：把同名变量放进仓库 Secrets。
"""
import os
from dataclasses import dataclass, field


@dataclass
class Config:
    # 学习通会话 Cookie（扫码登录后从自己浏览器复制，或由登录脚本写入 cookie.txt）
    cookie: str = ""
    cookie_file: str = "cookie.txt"

    # 巡检节流：每次请求之间至少间隔秒数，做一个温和的用户
    throttle_seconds: float = 0.8

    # 免打扰时段（本地时间），此间只放行 strong 级提醒
    quiet_start: int = 23  # 23:00
    quiet_end: int = 7     # 到次日 07:30 近似为 7 点（含 7 点前）
    quiet_end_minute: int = 30

    # 通知通道（任选，可多开）
    pushplus_token: str = ""
    serverchan_key: str = ""
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_pass: str = ""      # 邮箱授权码，不是登录密码
    mail_to: str = ""

    # 数据目录：快照与提醒状态
    data_dir: str = "data"

    @classmethod
    def from_env(cls) -> "Config":
        env = os.environ.get
        cfg = cls(
            cookie=env("XXT_COOKIE", ""),
            cookie_file=env("XXT_COOKIE_FILE", "cookie.txt"),
            throttle_seconds=float(env("XXT_THROTTLE", "0.8")),
            pushplus_token=env("PUSHPLUS_TOKEN", ""),
            serverchan_key=env("SERVERCHAN_KEY", ""),
            smtp_host=env("SMTP_HOST", ""),
            smtp_port=int(env("SMTP_PORT", "465")),
            smtp_user=env("SMTP_USER", ""),
            smtp_pass=env("SMTP_PASS", ""),
            mail_to=env("MAIL_TO", ""),
            data_dir=env("XXT_DATA_DIR", "data"),
        )
        if not cfg.cookie and os.path.exists(cfg.cookie_file):
            with open(cfg.cookie_file, "r", encoding="utf-8") as f:
                cfg.cookie = f.read().strip()
        return cfg

    def masked_summary(self) -> str:
        channels = []
        if self.pushplus_token:
            channels.append("PushPlus")
        if self.serverchan_key:
            channels.append("Server酱")
        if self.smtp_host and self.mail_to:
            channels.append("邮件")
        return (
            f"会话Cookie: {'已配置' if self.cookie else '未配置'}"
            f"（长度 {len(self.cookie)}，内容不显示）\n"
            f"通知通道: {', '.join(channels) if channels else '仅控制台输出'}\n"
            f"免打扰: {self.quiet_start}:00 - {self.quiet_end}:{self.quiet_end_minute:02d}\n"
            f"数据目录: {self.data_dir}"
        )
