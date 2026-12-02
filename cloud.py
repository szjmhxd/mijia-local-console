"""米家云端通道封装。

负责两件事：
1. 复用 mijiaAPI 的认证（auth.json，30 天有效，自动刷新 serviceToken）
2. 把「读属性 / 写属性 / 执行动作」收敛成和设备无关的三件套

云端是兜底通道：本地 miIO 不通（跨网段、BLE 设备、出门在外）时走这里。
代价是延迟 300ms–1s，且依赖外网。
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from mijiaAPI import mijiaAPI

AUTH_PATH = Path(__file__).resolve().parent / ".mijia" / "auth.json"


class CloudError(RuntimeError):
    pass


class Cloud:
    """线程安全的最小云端客户端。"""

    def __init__(self, auth_path: str | Path = AUTH_PATH):
        self._auth_path = str(Path(auth_path).resolve())
        self._api: mijiaAPI | None = None
        self._lock = threading.Lock()
        self._req_lock = threading.Lock()   # mijiaAPI 非线程安全，云端请求串行化
        self._last_ok = 0.0

    @property
    def api(self) -> mijiaAPI:
        with self._lock:
            if self._api is None:
                if not Path(self._auth_path).exists():
                    raise CloudError("未登录，请先运行 mijia_login.py 扫码")
                self._api = mijiaAPI(self._auth_path)
            return self._api

    def get_props(self, did: str, pairs: list[tuple[int, int]], retries: int = 1) -> dict[tuple[int, int], Any]:
        """读取属性，返回 {(siid, piid): value}；失败的项值为 None。"""
        items = [{"did": str(did), "siid": s, "piid": p} for s, p in pairs]
        last: Exception | None = None
        for _ in range(retries + 1):
            try:
                with self._req_lock:
                    rows = self.api.get_devices_prop(items)
                out: dict[tuple[int, int], Any] = {}
                for r in rows:
                    out[(r.get("siid"), r.get("piid"))] = r.get("value") if r.get("code") == 0 else None
                self._last_ok = time.time()
                return out
            except Exception as exc:  # 网络抖动 / token 刷新
                last = exc
                time.sleep(0.3)
        raise CloudError("云端读取失败: %s" % last)

    def set_props(self, did: str, items: list[tuple[int, int, Any]]) -> bool:
        rows = [{"did": str(did), "siid": s, "piid": p, "value": v} for s, p, v in items]
        try:
            with self._req_lock:
                ret = self.api.set_devices_prop(rows)
        except Exception as exc:
            raise CloudError("云端写入失败: %s" % exc) from exc
        return all(r.get("code") == 0 for r in ret)

    def action(self, did: str, siid: int, aiid: int, args: list | None = None) -> bool:
        item: dict[str, Any] = {"did": str(did), "siid": siid, "aiid": aiid}
        if args:
            item["in"] = args
        try:
            with self._req_lock:
                ret = self.api.run_action([item])
        except Exception as exc:
            raise CloudError("云端动作失败: %s" % exc) from exc
        if isinstance(ret, list):
            return all(r.get("code") == 0 for r in ret)
        return True

    def online(self) -> bool:
        """粗略判断云端可用性：最近 60 秒内有过成功请求。"""
        return time.time() - self._last_ok < 60

    def homes_list(self) -> list[dict]:
        """拉取用户所有家庭（含被共享的），用于家庭切换。元素含 id/name/roomlist 等。"""
        try:
            with self._req_lock:
                rows = self.api.get_homes_list()
        except Exception as exc:
            raise CloudError("云端家庭列表失败: %s" % exc) from exc
        self._last_ok = time.time()
        return rows or []

    def device_list(self, home_id: str = "888001737526") -> list[dict]:
        """拉取家庭设备列表，用于同步 IP / token / 在线状态。"""
        try:
            with self._req_lock:
                rows = self.api.get_devices_list(home_id)
        except Exception as exc:
            raise CloudError("云端设备列表失败: %s" % exc) from exc
        self._last_ok = time.time()
        return rows or []

    def statistics(self, did: str, key: str, data_type: str,
                   limit: int = 30, days: int = 30) -> list[tuple[str, float]]:
        """拉用电统计，返回 [(日期MM-DD, 数值), ...]，按时间升序。

        key 形如 "11.1"（siid.piid）。不同型号数值单位不同：
        cuco.plug.v3 返回的是 0.01 度整数，xiaomi.plug.04 直接是度。
        """
        import time as _t
        now = int(_t.time())
        try:
            with self._req_lock:
                rows = self.api.get_statistics({
                    "did": str(did), "key": key, "data_type": data_type,
                    "limit": limit, "time_start": now - days * 86400, "time_end": now,
                })
        except Exception as exc:
            raise CloudError("云端统计失败: %s" % exc) from exc
        self._last_ok = _t.time()
        out: list[tuple[str, float]] = []
        for r in rows or []:
            raw = r.get("value")
            try:
                v = eval(raw, {"__builtins__": {}}, {}) if isinstance(raw, str) else raw
                if isinstance(v, (list, tuple)):
                    v = v[0] if v else 0
                out.append((_t.strftime("%m-%d", _t.localtime(r.get("time", 0))), float(v)))
            except Exception:
                continue
        out.sort()
        return out
