#!/usr/bin/env python3
"""学习通扫码登录（一次扫码，长期有效）。

用法：
    python qr_login.py
脚本会生成二维码图片 qr.png 并打开轮询；用学习通 App 扫码并在 App 里
点「确认登录」后，脚本把新会话 Cookie 写入 cookie.txt。
之后把 cookie.txt 的内容更新到仓库 Secret XXT_COOKIE 即可完成续期。

关键实现要点（踩坑总结）：
- 取登录页、取二维码图、轮询状态必须在同一个 requests.Session 里完成，
  二维码 uuid 只有在同会话请求过 /createqr 后才被激活；
- 轮询参数 doubleFactorLogin / forbidotherlogin 要传网页里的固定值 "0"，
  传空字符串会在确认环节被服务器弹到错误页；
- 带上 X-Requested-With 头并种下 retainlogin=2（网页 JS 的“记住登录”），
  换来的会话带 p_auth_token 等长效 Cookie。
全程只读：只完成登录，不读取以外的任何操作更不会作答/提交作业。
"""

import re
import sys
import time

import requests

BASE = "https://passport2.chaoxing.com"


def main() -> int:
    s = requests.Session()
    s.headers["User-Agent"] = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

    def get(url, **kw):
        last = None
        for _ in range(3):
            try:
                return s.get(url, timeout=60, **kw)
            except requests.exceptions.RequestException as ex:
                last = ex
                time.sleep(2)
        raise last

    page = get(f"{BASE}/login", params={
        "fid": -1, "newversion": "true",
        "refer": "https://i.mooc.chaoxing.com/space/index"})
    uuid = re.findall(r'value="([0-9a-f]{32})" id="uuid"', page.text)[0]
    enc = re.findall(r'value="([0-9a-f]{32})" id="enc"', page.text)[0]
    img = get(f"{BASE}/createqr", params={"uuid": uuid, "fid": -1})
    with open("qr.png", "wb") as f:
        f.write(img.content)
    # 与网页 JS 一致：种下“记住登录”标记，会话更长效
    s.cookies.set("retainlogin", "2", domain="passport2.chaoxing.com", path="/")
    print("二维码已保存到 qr.png，请用学习通 App 扫码并在 App 里确认登录…")

    deadline = time.time() + 600
    scanned = False
    while time.time() < deadline:
        try:
            resp = s.post(
                f"{BASE}/getauthstatus/v2",
                data={"enc": enc, "uuid": uuid,
                      "doubleFactorLogin": "0", "forbidotherlogin": "0"},
                timeout=25, allow_redirects=False,
                headers={"X-Requested-With": "XMLHttpRequest"})
            data = resp.json()
        except Exception as ex:
            print("轮询异常，重试中：", ex)
            time.sleep(2)
            continue
        if data.get("status"):
            pairs = {}
            for c in s.cookies:
                pairs[c.name] = c.value
            with open("cookie.txt", "w") as f:
                f.write("; ".join(f"{k}={v}" for k, v in pairs.items()))
            print("登录成功！新 Cookie 已写入 cookie.txt")
            print("下一步：把 cookie.txt 内容更新到仓库 Secret XXT_COOKIE。")
            return 0
        t = str(data.get("type"))
        if t == "4" and not scanned:
            scanned = True
            print("已扫码，请在 App 里点确认登录…")
        elif t == "2":
            print("二维码已失效，请重新运行脚本。")
            return 2
        time.sleep(2)
    print("等待超时，请重新运行脚本。")
    return 3


if __name__ == "__main__":
    sys.exit(main())
