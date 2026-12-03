"""本地控制服务：FastAPI + 静态前端。

启动:
    python server.py            # 后台服务，浏览器访问 http://127.0.0.1:7788
    python main.py              # 独立窗口（pywebview）

设计:
    - 只监听本机 + 局域网，不做鉴权（自用工具，别暴露到公网）
    - 前端 2 秒轮询 /api/state，页面不可见时暂停
    - 设备读写全部走 Registry 的「本地优先 / 云端兜底」
"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from devices import Registry

BASE = Path(__file__).resolve().parent
WEB = BASE / "web"
PORT = int(os.environ.get("PORT", 7788))
DEVICE_HOME = "888001737526"   # 设备所在家庭（杰作北辰办公室）= 默认展示、离当前设备最近

app = FastAPI(title="米家本地控制台", docs_url=None, redoc_url=None)
reg = Registry()

if WEB.exists():
    app.mount("/static", StaticFiles(directory=str(WEB)), name="static")


@app.get("/")
def index():
    return FileResponse(str(WEB / "index.html"))


@app.get("/api/devices")
def api_devices():
    return reg.meta()


@app.get("/api/state")
def api_state(force: bool = False):
    return reg.states(force=force)


@app.get("/api/health")
def api_health():
    return {"ok": True, "cloud": reg.cloud.online(), "devices": len(reg.devices)}


@app.get("/api/version")
def api_version():
    """页面底部版本序列号：git 短提交号，用于确认前端已刷新。

    主路径直接读 .git（HEAD -> ref -> 对象无关的 ref 文件 / packed-refs），
    不依赖子进程 —— 部分托管环境下 spawn git 会失败，此前只能返回 "dev"。
    """
    try:
        gitdir = BASE / ".git"
        head = (gitdir / "HEAD").read_text(encoding="utf-8", errors="replace").strip()
        if head.startswith("ref:"):
            ref = head[4:].strip()
            sha = ""
            ref_file = gitdir / ref
            if ref_file.exists():
                sha = ref_file.read_text(encoding="utf-8", errors="replace").strip()
            else:
                packed = gitdir / "packed-refs"
                if packed.exists():
                    for line in packed.read_text(encoding="utf-8",
                                                 errors="replace").splitlines():
                        if line.startswith("#") or line.startswith("^"):
                            continue
                        parts = line.split()
                        if len(parts) == 2 and parts[1] == ref:
                            sha = parts[0]
                            break
        else:
            sha = head
        if not sha:
            raise ValueError("无法解析 HEAD")
        out = sha[:7]
        # 脏工作区标记：能跑 git 就标，跑不动就省略（不影响主功能）
        try:
            dirty = subprocess.check_output(
                ["git", "status", "--porcelain"],
                cwd=str(BASE), stderr=subprocess.DEVNULL, text=True,
                timeout=3,
            ).strip()
            if dirty:
                out += "+dirty"
        except Exception:
            pass
        return {"version": out}
    except Exception:
        return {"version": "dev"}


@app.get("/api/families")
def api_families():
    """家庭列表，默认展示设备所在家庭（离当前设备最近）。"""
    try:
        homes = reg.cloud.homes_list()
    except Exception as exc:
        return {"current": DEVICE_HOME, "homes": [], "error": str(exc)}
    out = []
    for h in homes:
        hid = str(h.get("id") or "")
        out.append({
            "id": hid,
            "name": h.get("name") or "未命名家庭",
            "is_device_home": hid == DEVICE_HOME,
            "rooms": len(h.get("roomlist") or []),
        })
    out.sort(key=lambda x: not x["is_device_home"])
    return {"current": DEVICE_HOME, "homes": out}


# 用电统计：key = "siid.piid"，单位换算系数（cuco 返回 0.01 度整数，xiaomi 直接是度）
ENERGY_SPEC = {
    "cuco.plug.v3":    {"key": "11.1", "scale": 0.01, "has_counter": True},
    "xiaomi.plug.04":  {"key": "11.1", "scale": 1.0,  "has_counter": False},
}


@app.get("/api/device/{did}/state")
def api_device_state(did: str):
    """单台设备的强制刷新状态（绕过缓存），供前端乐观更新后做确认查询。"""
    return _dev(did).read(force=True)


@app.get("/api/device/{did}/energy")
def api_energy(did: str):
    """用电信息：今日 / 昨日 / 近7日 / 近30日 用电量 + 今日开关次数。"""
    dev = _dev(did)
    spec = ENERGY_SPEC.get(dev.model)
    if spec is None:
        raise HTTPException(400, "该设备不支持用电统计")

    out: dict[str, Any] = {"did": dev.did, "name": dev.name, "unit": "度"}
    scale = spec["scale"]

    try:
        daily = reg.cloud.statistics(dev.did, spec["key"], "stat_day_v3", limit=32, days=32)
    except Exception as exc:
        return {"did": dev.did, "error": str(exc)}

    vals = {d: v * scale for d, v in daily}
    today = daily[-1][0] if daily else None
    out["today"] = round(vals[today], 2) if today else None
    out["today_date"] = today
    out["yesterday"] = round(vals[daily[-2][0]], 2) if len(daily) >= 2 else None
    out["week"] = round(sum(v for _, v in daily[-7:]) * scale, 2)
    out["month"] = round(sum(v for _, v in daily) * scale, 2)
    out["series"] = [{"d": d, "v": round(v * scale, 3)} for d, v in daily[-14:]]

    # 当前功率 / 累计电量 / 开关次数 / 设备温度（本地直读，快）
    try:
        st = dev.read(force=True)
        out["power_w"] = st.get("power_w")
        out["energy_total"] = st.get("energy")
        out["switch_count"] = st.get("switch_count")
        out["temp"] = st.get("plug_temp")
        out["channel"] = st.get("channel")
    except Exception:
        pass
    return out


def _dev(did: str):
    dev = reg.get(did)
    if dev is None:
        raise HTTPException(404, "设备不存在: %s" % did)
    return dev


@app.post("/api/device/{did}/toggle")
def api_toggle(did: str):
    return _dev(did).toggle()


@app.post("/api/device/{did}/set")
def api_set(did: str, body: dict[str, Any] = Body(...)):
    """body: {"siid":5,"piid":6,"value":55} 或 {"items":[[5,6,55],[5,10,8]]}"""
    dev = _dev(did)
    if "items" in body:
        items = [(int(s), int(p), v) for s, p, v in body["items"]]
    else:
        items = [(int(body["siid"]), int(body["piid"]), body["value"])]
    return dev.set_props(items)


@app.post("/api/device/{did}/action")
def api_action(did: str, body: dict[str, Any] = Body(...)):
    dev = _dev(did)
    return dev.action(int(body["siid"]), int(body["aiid"]), body.get("args"))


@app.post("/api/device/{did}/pot")
def api_pot(did: str, body: dict[str, Any] = Body(...)):
    """body: {"op":"start","mode":4} / {"op":"cancel"}
             / {"op":"set_kw","kw_temp":50,"kw_time":120,"auto":true}
    """
    dev = _dev(did)
    if dev.kind != "pot":
        raise HTTPException(400, "不是养生壶设备")
    op = body.get("op")
    if op == "start":
        return dev.pot_start(int(body.get("mode", 4)))
    if op == "cancel":
        return dev.pot_cancel()
    if op == "set_kw":
        return dev.pot_set_kw(
            kw_temp=body.get("kw_temp"),
            kw_time=body.get("kw_time"),
            auto=body.get("auto"),
            menu_id=body.get("menu_id"),
        )
    raise HTTPException(400, "未知操作: %s" % op)


def local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("223.5.5.5", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def serve(host: str = "0.0.0.0", port: int = PORT) -> None:
    print("米家控制台: http://127.0.0.1:%d" % port)
    ip = local_ip()
    if ip != "127.0.0.1":
        print("局域网访问: http://%s:%d" % (ip, port))
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    serve()
