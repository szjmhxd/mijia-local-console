"""米家二维码登录：自动轮换二维码，直到扫码成功。

用法:
    python mijia_login.py

行为:
    每 240 秒换一张二维码，写到 .mijia/qr.png（路径固定），最多轮换 8 轮。
    扫码成功后认证信息写入 .mijia/auth.json，30 天内复用。
    .mijia/cycle.txt 记录当前是第几张、生成时间，便于外部判断是否过期。
"""

import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests
from mijiaAPI import mijiaAPI

BASE = Path(__file__).resolve().parent
AUTH_DIR = BASE / ".mijia"
AUTH_FILE = AUTH_DIR / "auth.json"
QR_FILE = AUTH_DIR / "qr.png"
CYCLE_FILE = AUTH_DIR / "cycle.txt"

ROUND_SECONDS = 240
MAX_ROUNDS = 8


def complete_login(api: mijiaAPI, login_data: dict, timeout: int) -> dict:
    headers = {
        "User-Agent": api.user_agent,
        "Accept-Encoding": "gzip",
        "Content-Type": "application/x-www-form-urlencoded",
        "Connection": "keep-alive",
    }
    session = requests.Session()
    lp_ret = session.get(login_data["lp"], headers=headers, timeout=timeout)
    lp_data = api._handle_ret(lp_ret)

    for key in ["psecurity", "nonce", "ssecurity", "passToken", "userId", "cUserId"]:
        api.auth_data[key] = lp_data[key]
    session.get(lp_data["location"], headers=headers)
    api.auth_data.update(session.cookies.get_dict())
    api.auth_data["expireTime"] = int((datetime.now() + timedelta(days=30)).timestamp() * 1000)
    api._save_auth_data()
    api._init_session()
    return api.auth_data


def main() -> int:
    AUTH_DIR.mkdir(parents=True, exist_ok=True)
    api = mijiaAPI(str(AUTH_FILE))

    for rnd in range(1, MAX_ROUNDS + 1):
        try:
            data = api._get_qr_login_data()
        except Exception as exc:
            print("[WARN] 第 %d 轮获取二维码失败: %s" % (rnd, exc), flush=True)
            time.sleep(3)
            continue

        if data.get("refreshed"):
            print("[OK] token 仍有效，无需扫码", flush=True)
            _report(api)
            return 0

        qr_url = data.get("qr") or data.get("loginUrl")
        try:
            img = requests.get(qr_url, timeout=20)
            img.raise_for_status()
            QR_FILE.write_bytes(img.content)
        except Exception as exc:
            print("[WARN] 二维码保存失败: %s" % exc, flush=True)

        CYCLE_FILE.write_text("%d %d\n" % (rnd, int(time.time())), encoding="utf-8")
        print("[QR#%d] 已更新 %s（有效约 4 分钟）" % (rnd, QR_FILE), flush=True)

        try:
            auth = complete_login(api, data, timeout=ROUND_SECONDS)
        except Exception as exc:
            print("[QR#%d] 未完成: %s" % (rnd, exc), flush=True)
            continue

        print("[OK] 登录成功  userId=%s" % auth.get("userId"), flush=True)
        print("[AUTH] %s" % AUTH_FILE, flush=True)
        QR_FILE.unlink(missing_ok=True)
        CYCLE_FILE.write_text("done\n", encoding="utf-8")
        _report(api)
        return 0

    print("[FAIL] 轮换 %d 轮仍未扫码，退出" % MAX_ROUNDS, flush=True)
    return 2


def _report(api: mijiaAPI) -> None:
    try:
        homes = api.get_homes_list()
        print("\n=== 家庭列表 ===")
        for h in homes:
            print("  id=%s  name=%s" % (h.get("id"), h.get("name")))
        print("\n=== 设备列表 ===")
        for h in homes:
            try:
                for d in api.get_devices_list(h["id"]):
                    print("  %-22s did=%-12s model=%-30s online=%s" % (
                        str(d.get("name"))[:22], d.get("did"), d.get("model"), d.get("isOnline")))
            except Exception as exc:
                print("  [%s] 拉取失败: %s" % (h.get("name"), exc))
    except Exception as exc:
        print("[WARN] 拉取设备列表失败:", exc)


if __name__ == "__main__":
    sys.exit(main())
