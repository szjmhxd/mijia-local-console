"""设备注册表与「本地优先、云端兜底」的路由层。

设计原则：
1. 本地 miIO 优先 —— 47–600ms，不依赖外网，米家改版也不受影响
2. 本地失败自动降级云端，并冷却 60 秒，避免每个请求都白等一次超时
3. 上层只看到统一的 state dict 和 set/action，不关心走哪条通道

支持的设备类型：养生壶、插座、加湿器、温湿度计（BLE，仅云端）
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from cloud import Cloud, CloudError
from miio_local import MiioError, MiioLocal, MiioRejected

BASE = Path(__file__).resolve().parent
CONFIG = BASE / "office_devices.json"

LOCAL_COOLDOWN = 60.0      # 本地失败后的冷却秒数
LOCAL_TTL = 1.5            # 本地状态缓存秒数
CLOUD_TTL = 20.0           # 云端状态缓存秒数（BLE 设备刷新慢）
IP_REFRESH_MIN = 120.0     # IP 最短刷新间隔（秒），防止每次失败都打一次云端列表
SET_MENU_MIN_GAP = 20.0    # set-menu 最短间隔（秒）：实测 6 秒间隔连发 8 次即把固件 action 打挂
SET_MENU_WINDOW = 600.0    # 限流统计窗口（秒）
SET_MENU_MAX_IN_WINDOW = 4 # 窗口内最多 set-menu 次数
SET_MENU_DEAD_TIME = 600.0 # 一旦 action 超时，判定固件已挂，冷却期内拒绝再写

POT_STATUS = {
    1: "空闲", 2: "加热中", 3: "预约中", 4: "保温中",
    5: "离壶空闲", 6: "离壶加热", 7: "离壶预约", 8: "离壶保温",
    9: "故障", 10: "升级中", 11: "烹饪完成",
}
POT_MODES = {0: "煮茶", 1: "果茶", 2: "银耳", 3: "炖汤", 4: "烧水", 5: "保温", 6: "火力", 7: "自定义"}
POT_FAULT = {0: "正常", 1: "E10", 2: "E05", 3: "E11"}

KIND_BY_MODEL = {
    "chunmi.health_pot.cmpa1": "pot",
    "xiaomi.plug.04": "plug",
    "cuco.plug.v3": "plug",
    "deerma.humidifier.jsq2g": "humid",
    "miaomiaoce.sensor_ht.t6": "th",
}

# 云端 name 在用户未改名时是英文默认值，这里补中文（用户自己改过名的优先）
CN_NAME_BY_MODEL = {
    "chunmi.health_pot.cmpa1": "米家智能多功能养生壶",
    "deerma.humidifier.jsq2g": "米家除菌加湿器 2",
    "miaomiaoce.sensor_ht.t6": "米家蓝牙温湿度计2",
    "xiaomi.plug.04": "智能插座",
    "cuco.plug.v3": "智能插座",
}


def _is_cjk(s: str) -> bool:
    return any("\u4e00" <= c <= "\u9fff" for c in s)


def display_name(cfg: dict) -> str:
    """云端名含中文就用它（用户改过名），否则按 model 补中文名。"""
    raw = str(cfg.get("name") or "").strip()
    if raw and _is_cjk(raw):
        return raw
    return CN_NAME_BY_MODEL.get(cfg.get("model", ""), raw or "未命名设备")


class Device:
    def __init__(self, cfg: dict, cloud: Cloud, registry: "Registry | None" = None):
        self.cfg = cfg
        self.name: str = display_name(cfg)
        self.model: str = cfg["model"]
        self.did: str = str(cfg["did"])
        self.token: str = cfg.get("token") or ""
        self.ip: str = cfg.get("localip") or ""
        self.online: bool = bool(cfg.get("isOnline"))
        self.kind: str = KIND_BY_MODEL.get(self.model, "unknown")
        self._cloud = cloud
        self._registry = registry
        self._local: MiioLocal | None = None
        self._local_down_until = 0.0
        self._cache: dict | None = None
        self._cache_at = 0.0
        self._last_channel = "-"
        self._last_error = ""
        self._last_set_menu = 0.0
        self._set_menu_log: list[float] = []     # 近期 set-menu 时间戳（限流窗口）
        self._set_menu_dead_until = 0.0          # 固件 action 卡死判定的冷却截止
        self._kw_time_true: int | None = None    # auto 开启时回读到的真实保温时长（关闭时字段别名）
        self._last_local_ok = 0.0                # 最近一次本地读成功的时间戳

    # ---------- 通道选择 ----------

    def _local_client(self) -> MiioLocal:
        if self._local is None:
            self._local = MiioLocal(self.ip, self.token, did=self.did, timeout=2.5)
        return self._local

    @property
    def local_available(self) -> bool:
        return self.kind != "th" and bool(self.ip) and bool(self.token) and time.time() >= self._local_down_until

    def _mark_local_down(self, reason: str) -> None:
        self._local_down_until = time.time() + LOCAL_COOLDOWN
        self._last_error = reason
        # 销毁坏连接：设备重启会重置握手 ts，缓存的旧会话包会被静默丢弃，
        # 只设冷却时间戳会让 60 秒后的重试继续用同一个坏连接，永远恢复不了。
        self._local = None
        # DHCP 换 IP 是本地通道失效的头号原因，失败后立刻尝试从云端刷新地址
        if self._registry is not None:
            self._registry.refresh_ip(self)

    # ---------- 读 ----------

    READ_PAIRS = {
        "pot": [(2, 1), (2, 2), (2, 3), (2, 4), (5, 1), (5, 2),
                (5, 4), (5, 6), (5, 7), (5, 8), (5, 10), (5, 24)],
        "plug": [(2, 1), (2, 3), (11, 1), (11, 2), (12, 1), (12, 2)],
        "humid": [(2, 1), (2, 5), (2, 6), (2, 7), (2, 8), (3, 1), (3, 7)],
        "th": [(3, 1001), (3, 1008), (2, 1003)],
    }

    def read(self, force: bool = False) -> dict:
        ttl = CLOUD_TTL if self.kind == "th" else LOCAL_TTL
        if not force and self._cache and time.time() - self._cache_at < ttl:
            return self._cache

        pairs = self.READ_PAIRS.get(self.kind, [])
        values: dict[tuple[int, int], Any] = {}

        if self.local_available:
            try:
                for r in self._local_client().get_props(pairs):
                    if r.get("code") == 0:
                        values[(r["siid"], r["piid"])] = r.get("value")
                if values:
                    self._last_local_ok = time.time()
                self._last_channel = "local"
            except MiioRejected as exc:
                # 设备业务层拒绝：本地链路没问题，不冷却、不刷 IP，直接走云端兜底
                self._last_error = str(exc)
                values = {}
            except (MiioError, KeyError) as exc:
                self._mark_local_down(str(exc))
                values = {}

        if not values:
            try:
                values = self._cloud.get_props(self.did, pairs)
                self._last_channel = "cloud"
            except CloudError as exc:
                self._last_error = str(exc)
                self._last_channel = "error"
                values = {}

        state = self._normalize(values)
        state.update({
            "did": self.did, "name": self.name, "kind": self.kind, "model": self.model,
            "channel": self._last_channel,
            "error": self._last_error if not values else "",
            "ts": int(time.time() * 1000),
        })
        self._cache, self._cache_at = state, time.time()
        return state

    def _normalize(self, v: dict) -> dict:
        if self.kind == "pot":
            status = v.get((2, 1))
            left = v.get((2, 4))
            kw_time = v.get((5, 24))
            running = status in (2, 3, 4, 6, 7, 8)
            return {
                "on": running,
                "running": running,
                "status": status,
                "status_text": POT_STATUS.get(status, "未知"),
                "fault": v.get((2, 2)),
                "fault_text": POT_FAULT.get(v.get((2, 2)), "-"),
                "mode": v.get((2, 3)),
                "mode_text": POT_MODES.get(v.get((2, 3)), "-"),
                "left_time": left,
                # 预计完成时刻（本地时间戳秒），空闲/已完成时不给
                "finish_at": (int(time.time()) + left * 60) if (running and left) else None,
                "temp": v.get((5, 4)),
                "kw_temp": v.get((5, 6)),
                "kw_time": kw_time,
                "ctrl_temp": v.get((5, 7)),
                "auto_keepwarm": v.get((5, 8)),
                "power": v.get((5, 10)),
                # 当前装载的菜单与总时长：写保温参数时用来选 cook-data 基底
                "menu_id": v.get((5, 1)),
                "cook_total": v.get((5, 2)),
                # 保温参数在 spec 里是 read/notify，云端明确返回「Property不可写」；
                # 但可随 cook-data 经 set-menu 装载写入（见 cookdata.py）
                "kw_writable": True,
            }
        if self.kind == "plug":
            return {
                "on": v.get((2, 1)),
                "fault": v.get((2, 3)),
                "energy": v.get((11, 1)),
                "power_w": v.get((11, 2)),
                "switch_count": v.get((12, 1)),
                "plug_temp": v.get((12, 2)),
            }
        if self.kind == "humid":
            return {
                "on": v.get((2, 1)),
                "fan_level": v.get((2, 5)),
                "target_rh": v.get((2, 6)),
                "status": v.get((2, 7)),
                "mode": v.get((2, 8)),
                "rh": v.get((3, 1)),
                "temp": v.get((3, 7)),
            }
        if self.kind == "th":
            return {
                "temp": v.get((3, 1001)),
                "rh": v.get((3, 1008)),
                "battery": v.get((2, 1003)),
            }
        return {}

    # ---------- 写 ----------

    def set_props(self, items: list[tuple[int, int, Any]]) -> dict:
        if self.local_available:
            try:
                ret = self._local_client().set_props(items)
                self._cache = None
                ok = all(r.get("code") == 0 for r in ret)
                return {"ok": ok, "channel": "local", "raw": ret}
            except MiioRejected as exc:
                # 设备明确拒绝（如状态门控 / 属性不可写）：本地没坏，别冷却也别回落
                self._cache = None
                return {"ok": False, "channel": "local", "code": exc.code,
                        "error": str(exc)}
            except MiioError as exc:
                self._mark_local_down(str(exc))
        try:
            ok = self._cloud.set_props(self.did, items)
            self._cache = None
            return {"ok": ok, "channel": "cloud"}
        except CloudError as exc:
            return {"ok": False, "channel": "cloud", "error": str(exc)}

    def action(self, siid: int, aiid: int, args: list | None = None) -> dict:
        if self.local_available:
            try:
                ret = self._local_client().action(siid, aiid, args)
                self._cache = None
                return {"ok": True, "channel": "local", "raw": ret}
            except MiioRejected as exc:
                # 例如保温/烹饪进行中 set-menu 回 -9998：设备状态门控，不是链路故障
                self._cache = None
                return {"ok": False, "channel": "local", "code": exc.code,
                        "error": str(exc)}
            except MiioError as exc:
                self._mark_local_down(str(exc))
        try:
            ok = self._cloud.action(self.did, siid, aiid, args)
            self._cache = None
            return {"ok": ok, "channel": "cloud"}
        except CloudError as exc:
            return {"ok": False, "channel": "cloud", "error": str(exc)}

    # 语义动作
    def toggle(self) -> dict:
        return self.action(2, 1)

    def pot_start(self, mode: int) -> dict:
        return self.action(2, 1, [int(mode)])

    def pot_cancel(self) -> dict:
        return self.action(2, 2)

    def pot_set_kw(self, kw_temp: int | None = None, kw_time: int | None = None,
                   auto: bool | None = None, menu_id: int | None = None) -> dict:
        """写保温参数（保温温度 / 保温时长 / 烹饪后自动保温）。

        这三项在 spec 里是 read/notify：云端 set 返回「Property不可写」，
        本地 set_props 是假成功（返回 0 但读回不变）。
        真正的写入路径是米家 App 的做法 —— 把参数编进 cook-data，
        经 set-menu(siid5 aiid3, piid26) `info_<300hex>,bell_00` 静默装载，
        设备解析后写进可读字段。bell_00 = 不响铃、不启动烹饪。

        设备运行中（加热/保温/预约）固件会拒 set-menu（-9998 状态门控），
        这里先读状态给出明确报错，避免用户以为写进去了。
        """
        import cookdata

        if kw_temp is None and kw_time is None and auto is None:
            return {"ok": False, "error": "没有要写入的参数"}

        # 先做参数校验（纯本地，不碰设备）：范围错要立刻报，别被设备状态盖住
        bases = cookdata.load_bases()

        def _validate() -> str:
            try:
                if kw_temp is not None:
                    t = int(kw_temp)
                    if not (cookdata.KW_TEMP_MIN <= t <= cookdata.KW_TEMP_MAX):
                        return "保温温度需在 %d..%d°C" % (cookdata.KW_TEMP_MIN,
                                                        cookdata.KW_TEMP_MAX)
                if kw_time is not None:
                    w = int(kw_time)
                    if not (0 <= w <= cookdata.KW_TIME_MAX):
                        return "保温时长需在 0..%d 分钟" % cookdata.KW_TIME_MAX
            except (TypeError, ValueError):
                return "保温温度 / 保温时长必须是数字"
            return ""

        err = _validate()
        if err:
            return {"ok": False, "error": err}

        # 固件保护：实测连发十几次 set-menu 后，固件 action 处理会整个卡死
        # （get_props 正常、所有 action 8s 超时），只能断电恢复。
        # 一旦出现「本地可用但 action 超时回落云端」，判定固件已挂，冷却期内拒绝再写。
        now = time.time()
        if now < self._set_menu_dead_until:
            left = int(self._set_menu_dead_until - now)
            return {"ok": False, "error":
                    "设备本地控制无响应（疑似固件卡死），%d 秒内暂停写入；"
                    "持续无响应请断电重启水壶" % left}
        self._set_menu_log = [t for t in self._set_menu_log
                              if now - t < SET_MENU_WINDOW]
        if len(self._set_menu_log) >= SET_MENU_MAX_IN_WINDOW:
            return {"ok": False, "error":
                    "写入过于频繁（%d 分钟内已写 %d 次），为保护固件已暂停，稍后再试"
                    % (int(SET_MENU_WINDOW // 60), SET_MENU_MAX_IN_WINDOW)}

        st = self.read(force=True)
        if st.get("running"):
            return {"ok": False, "error": "设备正在%s，需先结束再改保温参数"
                    % st.get("status_text", "运行")}

        # 基底优先用设备当前装载的菜单，其次调用方指定，最后回退保温菜单
        cur = st.get("menu_id")
        target = menu_id if menu_id in bases else (
            cur if cur in bases else (6 if 6 in bases else next(iter(bases), None)))
        if target is None:
            return {"ok": False, "error": "没有可用的 cook-data 基底菜谱"}

        # 未指定的参数用设备当前值填充，不能用基底值 —— set-menu 是整包覆盖，
        # 只写一项时另一项会被基底值冲掉（实测：只关自动保温，保温时长被打回 120）。
        #
        # 字段别名（实测）：auto 关闭时，设备可读的「保温时长」回显的是烹饪时长
        # duration(byte8/9)，不是 cook-data 的 byte17/18。所以 auto 开着时的回读
        # 才是真实保温时长，先记下来；auto 关着时优先用记住的真实值填充。
        if st.get("auto_keepwarm") and st.get("kw_time") is not None:
            self._kw_time_true = st.get("kw_time")
        if kw_temp is None:
            kw_temp = st.get("kw_temp")
        if kw_time is None:
            if st.get("auto_keepwarm"):
                kw_time = st.get("kw_time")
            else:
                kw_time = (self._kw_time_true if self._kw_time_true is not None
                           else st.get("kw_time"))
        if auto is None:
            auto = st.get("auto_keepwarm")

        # 保温菜单(menu 6)：烹饪时长与保温时长是同一个东西，同步写，
        # 这样 auto 关闭时回读的 duration 也等于用户设的保温时长。
        duration = kw_time if (auto is False and target == 6) else None

        try:
            payload = cookdata.build(target, kw_temp=kw_temp, kw_time=kw_time,
                                     auto=auto, duration=duration)
        except cookdata.CookDataError as exc:
            return {"ok": False, "error": str(exc)}

        # 本地冷却中就别发了：云端不支持 set-menu，发了只会得到误导性的「被拒绝」
        if not self.local_available:
            left = int(self._local_down_until - time.time())
            return {"ok": False, "error":
                    "本地通道冷却中（上次通信失败），约 %d 秒后可重试；"
                    "若持续失败请检查设备网络" % max(left, 1)}

        # 节流：连发 set-menu 会把固件的 action 处理打挂（读正常、action 全超时，只能断电恢复）
        gap = time.time() - self._last_set_menu
        if gap < SET_MENU_MIN_GAP:
            time.sleep(SET_MENU_MIN_GAP - gap)
        self._last_set_menu = time.time()
        self._set_menu_log.append(self._last_set_menu)
        local_was = self.local_available
        ret = self.action(5, 3, [{"piid": 26, "value": "info_%s,bell_00" % payload}])
        if not ret.get("ok"):
            # 本地可用却回落到云端 = 本地 action 超时（MiioError），固件多半已卡死
            if local_was and ret.get("channel") == "cloud":
                self._set_menu_dead_until = time.time() + SET_MENU_DEAD_TIME
                return {"ok": False, "channel": "cloud", "code": ret.get("code"),
                        "error": "设备本地控制无响应（疑似固件卡死），已暂停写入 %d 分钟；"
                                 "持续无响应请断电重启水壶"
                                 % int(SET_MENU_DEAD_TIME // 60)}
            return {"ok": False, "channel": ret.get("channel"),
                    "code": ret.get("code"),
                    "error": ret.get("error") or "set-menu 被设备拒绝"}

        # 回读校验：设备解析 cook-data 是异步的，实测 0.3s 时可能只更新了一半
        # （温度已变、时长还是旧值），所以轮询到全部一致或超时为止。
        want = {"kw_temp": kw_temp, "kw_time": kw_time, "auto_keepwarm": auto}
        want = {k: v for k, v in want.items() if v is not None}
        if auto is False and target != 6:
            # auto 关闭时回读的保温时长是 duration，保温菜单已同步写所以能对上，
            # 其他菜单没同步（会改动菜谱烹饪时长），无法校验，跳过这一项。
            want.pop("kw_time", None)
        after: dict = {}
        mismatch: dict = {}
        for _ in range(8):
            time.sleep(0.4)
            after = self.read(force=True)
            got = {k: after.get(k) for k in want}
            mismatch = {k: (want[k], got[k]) for k in want if got[k] != want[k]}
            if not mismatch:
                break
        got = {k: after.get(k) for k in want}
        return {
            "ok": not mismatch,
            "channel": ret.get("channel"),
            "menu_id": target,
            "menu_name": bases[target].get("name"),
            "sent": want,
            "readback": got,
            "mismatch": mismatch or None,
            "error": ("回读不一致: %s" % mismatch) if mismatch else "",
        }


class Registry:
    def __init__(self):
        self.cloud = Cloud()
        self.devices: list[Device] = []
        if CONFIG.exists():
            for cfg in json.loads(CONFIG.read_text(encoding="utf-8")):
                self.devices.append(Device(cfg, self.cloud, registry=self))
        self._by_did = {d.did: d for d in self.devices}
        self._ip_refreshed_at = 0.0

    def all(self) -> list[Device]:
        return self.devices

    def get(self, did: str) -> Device | None:
        return self._by_did.get(str(did))

    def refresh_ip(self, dev: Device) -> bool:
        """从云端拉最新设备列表，把漂移的 IP / token / 在线状态同步回来。

        DHCP 续租会换 IP（实测 .157 -> .111），本地通道会因此静默失效。
        带 120 秒节流，避免每次超时都打一次云端。
        """
        now = time.time()
        if now - self._ip_refreshed_at < IP_REFRESH_MIN:
            return False
        try:
            rows = self.cloud.device_list()
        except Exception:
            return False
        self._ip_refreshed_at = now
        changed = False
        for row in rows:
            d = self._by_did.get(str(row.get("did")))
            if d is None:
                continue
            new_ip = row.get("localip") or ""
            new_token = row.get("token") or ""
            if new_ip and new_ip != d.ip:
                # 云端 localip 有滞后（实测设备已 .111 -> .2.51，云端仍报 .111）。
                # 本地最近还能读通就别覆盖 —— 覆盖成死 IP 会把可用通道打断。
                if time.time() - d._last_local_ok < IP_REFRESH_MIN:
                    continue
                d.ip = new_ip
                d.cfg["localip"] = new_ip
                d._local = None            # 强制按新 IP 重建连接
                d._local_down_until = 0.0  # 立刻允许重试本地
                changed = True
            if new_token and new_token != d.token:
                d.token = new_token
                d.cfg["token"] = new_token
                d._local = None
                changed = True
            if "isOnline" in row:
                d.online = bool(row.get("isOnline"))
        if changed:
            print("[ip] 已从云端刷新设备地址")
        return changed

    def meta(self) -> list[dict]:
        return [{
            "did": d.did, "name": d.name, "kind": d.kind, "model": d.model,
            "ip": d.ip, "online": d.online,
        } for d in self.devices]

    def states(self, force: bool = False) -> list[dict]:
        """并发读取全部设备，单台失败不影响整体。

        BLE 温湿度计走云端且慢：缓存过期时先回旧值、后台刷新（stale-while-
        revalidate），避免它把整个列表的响应拖到秒级。
        """
        from concurrent.futures import ThreadPoolExecutor

        def one(d: Device) -> dict:
            try:
                if (not force and d.kind == "th" and d._cache
                        and time.time() - d._cache_at >= CLOUD_TTL
                        and not getattr(d, "_bg_refresh", False)):
                    d._bg_refresh = True

                    def bg(dev=d):
                        try:
                            dev.read(force=True)
                        except Exception:
                            pass
                        finally:
                            dev._bg_refresh = False

                    import threading
                    threading.Thread(target=bg, daemon=True).start()
                    return d._cache
                return d.read(force=force)
            except Exception as exc:
                return {"did": d.did, "name": d.name, "kind": d.kind,
                        "error": str(exc), "channel": "error"}

        with ThreadPoolExecutor(max_workers=8) as pool:
            return list(pool.map(one, self.devices))
