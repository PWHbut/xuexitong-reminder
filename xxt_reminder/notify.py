"""通知通道：插件式。每个通道实现 send(title, body)，互不依赖，
一个失败自动尝试下一个，全部失败也不影响巡检本身（事件已落盘）。
"""
from __future__ import annotations

import smtplib
from email.mime.text import MIMEText

import requests


class ConsoleChannel:
    name = "console"

    def send(self, title: str, body: str) -> bool:
        print(f"[通知] {title}\n{body}")
        return True


class PushPlusChannel:
    name = "pushplus"

    def __init__(self, token: str):
        self.token = token

    def send(self, title: str, body: str) -> bool:
        resp = requests.post("https://www.pushplus.plus/send", json={
            "token": self.token, "title": title, "content": body,
            "template": "txt",
        }, timeout=20)
        return resp.ok and resp.json().get("code") == 200


class ServerChanChannel:
    name = "serverchan"

    def __init__(self, key: str):
        self.key = key

    def send(self, title: str, body: str) -> bool:
        resp = requests.post(f"https://sctapi.ftqq.com/{self.key}.send",
                             data={"title": title, "desp": body}, timeout=20)
        return resp.ok


class EmailChannel:
    name = "email"

    def __init__(self, host: str, port: int, user: str, password: str, to: str):
        self.host, self.port, self.user = host, port, user
        self.password, self.to = password, to

    def send(self, title: str, body: str) -> bool:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = title
        msg["From"] = self.user
        msg["To"] = self.to
        with smtplib.SMTP_SSL(self.host, self.port, timeout=20) as s:
            s.login(self.user, self.password)
            s.send_message(msg)
        return True


def build_channels(cfg) -> list:
    channels = [ConsoleChannel()]
    if cfg.pushplus_token:
        channels.append(PushPlusChannel(cfg.pushplus_token))
    if cfg.serverchan_key:
        channels.append(ServerChanChannel(cfg.serverchan_key))
    if cfg.smtp_host and cfg.mail_to:
        channels.append(EmailChannel(cfg.smtp_host, cfg.smtp_port,
                                     cfg.smtp_user, cfg.smtp_pass, cfg.mail_to))
    return channels


def dispatch(events, channels) -> dict[str, int]:
    """把事件发到所有已配置通道；返回每通道成功数。"""
    stats: dict[str, int] = {}
    for ev in events:
        for ch in channels:
            try:
                if ch.send(ev.title, ev.body):
                    stats[ch.name] = stats.get(ch.name, 0) + 1
            except Exception as exc:  # 通道故障不中断巡检
                print(f"[警告] 通道 {ch.name} 发送失败: {exc}")
    return stats
