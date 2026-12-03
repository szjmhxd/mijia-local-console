"""米家设备本地 miIO 协议客户端（无第三方协议库依赖）。

只做三件事：get_properties / set_properties / action，够控制 WiFi 米家设备。

协议要点（与 python-miio 实现逐字节对齐，细节错一个字节设备就静默丢包）:
    握手:   固定 32 字节常量 21310020 ffffffff *7，设备回 32 字节
            回包 bytes[8:12] 是 device_id，bytes[12:16] 是设备时间戳（大端）
    请求头: magic(2,大端) length(2,大端) unknown(4)=0 device_id(4) ts(4,大端)
            ts = 设备回的时间戳 + 1
    校验和: MD5(header + token + 密文)      <-- 注意包含密文，不是只有 header
    负载:   PKCS7 填充（先补一个 0x00 再 PKCS7），AES-128-CBC
            key = MD5(token)，iv = MD5(key + token)

常见坑:
    1. hello 是固定常量，不要自己算 MD5
    2. 校验和必须包含密文，否则设备完全静默（不返 ICMP，不返错误）
    3. 异常端口返回 ICMP 不可达，但 54321 被静默丢弃 —— 不能用 ping 判断链路
"""

from __future__ import annotations

import hashlib
import json
import socket
import struct
import time
from typing import Any

from Crypto.Cipher import AES

MAGIC = 0x2131
PORT = 54321
HELLO = bytes.fromhex("21310020ffffffffffffffffffffffffffffffffffffffffffffffffffffffff")


class MiioError(RuntimeError):
    """本地 miIO 通信失败。"""


class MiioRejected(MiioError):
    """设备受理了请求但业务上拒绝（error.code != 0）。

    和传输故障分开：设备返回 -9998 之类的状态门控拒绝时，
    本地通道其实好好的，不该被 mark_down、也不该回落云端重试。
    """

    def __init__(self, code: Any, message: Any):
        super().__init__("设备返回错误 code=%s message=%s" % (code, message))
        self.code = code
        self.message = message


class MiioLocal:
    """单个设备的本地 miIO 连接。首次请求自动握手，之后复用 device_id / ts。"""

    def __init__(self, ip: str, token: str, did: int | str | None = None, timeout: float = 3.0):
        self.ip = ip
        self.token = bytes.fromhex(token)
        self.did = str(did) if did is not None else None
        self.timeout = timeout
        self._key = hashlib.md5(self.token).digest()
        self._iv = hashlib.md5(self._key + self.token).digest()
        self._device_id: bytes | None = None
        self._ts = 0
        self._msg_id = 0

    # ---------- 底层 ----------

    def _next_id(self) -> int:
        self._msg_id = (self._msg_id + 1) & 0xFFFF
        return self._msg_id or 1

    def _handshake(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(self.timeout)
        last_err: Exception | None = None
        try:
            for _ in range(3):
                try:
                    sock.sendto(HELLO, (self.ip, PORT))
                    data, _addr = sock.recvfrom(1024)
                except socket.timeout:
                    continue
                except OSError as exc:
                    # Windows 上设备重启/端口被清时会抛 ConnectionResetError，
                    # 它是 OSError 子类；不吞掉会直接打成 HTTP 500。
                    last_err = exc
                    time.sleep(0.2)
                    continue
                if len(data) < 32 or data[:2] != b"\x21\x31":
                    raise MiioError("握手回包异常: %s" % data[:16].hex())
                self._device_id = data[8:12]
                self._ts = int.from_bytes(data[12:16], "big")
                return
            raise MiioError("握手无响应（IP=%s，设备离线 / 非米家设备 / UDP 54321 被拦）: %s"
                            % (self.ip, last_err or "超时"))
        finally:
            sock.close()

    def _build(self, payload: dict) -> bytes:
        plain = json.dumps(payload, separators=(",", ":")).encode() + b"\x00"
        pad = 16 - len(plain) % 16
        plain += bytes([pad]) * pad
        body = AES.new(self._key, AES.MODE_CBC, self._iv).encrypt(plain)
        self._ts += 1
        header = struct.pack(">HH", MAGIC, 32 + len(body)) + b"\x00\x00\x00\x00"
        header += self._device_id + struct.pack(">I", self._ts)
        checksum = hashlib.md5(header + self.token + body).digest()
        return header + checksum + body

    def _decode(self, data: bytes) -> dict:
        if len(data) < 32:
            raise MiioError("回包过短: %d 字节" % len(data))
        if data[:2] != b"\x21\x31":
            raise MiioError("magic 不匹配: %s" % data[:2].hex())
        body = data[32:]
        expect = hashlib.md5(data[:16] + self.token + body).digest()
        if data[16:32] != expect:
            raise MiioError("校验和不匹配，token 可能错误")
        plain = AES.new(self._key, AES.MODE_CBC, self._iv).decrypt(body)
        if plain:
            plain = plain[:-plain[-1]]           # 去掉 PKCS7 填充
        plain = plain.rstrip(b"\x00")
        try:
            return json.loads(plain.decode("utf-8", "replace"))
        except json.JSONDecodeError as exc:
            raise MiioError("回包不是 JSON: %r" % plain[:200]) from exc

    def request(self, method: str, params: Any = None, retries: int = 2) -> Any:
        if self._device_id is None:
            self._handshake()
        payload = {"id": self._next_id(), "method": method}
        if params is not None:
            payload["params"] = params
        packet = self._build(payload)
        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(self.timeout)
            try:
                sock.sendto(packet, (self.ip, PORT))
                data, _ = sock.recvfrom(4096)
                resp = self._decode(data)
            except socket.timeout:
                last_exc = MiioError("设备无响应（IP=%s）" % self.ip)
                # 设备重启会重置握手 ts，旧会话的包会被静默丢弃。
                # 超时后作废会话，下次重试重新握手拿新 ts。
                self._device_id = None
                time.sleep(0.2)
                if attempt < retries:
                    self._handshake()
                    payload = {"id": self._next_id(), "method": method}
                    if params is not None:
                        payload["params"] = params
                    packet = self._build(payload)
                continue
            except OSError as exc:
                last_exc = MiioError("网络错误: %s" % exc)
                time.sleep(0.2)
                continue
            finally:
                sock.close()
            if "error" in resp:
                err = resp["error"]
                raise MiioRejected(err.get("code"), err.get("message"))
            return resp.get("result", resp)
        raise last_exc  # type: ignore[misc]

    # ---------- 语义封装 ----------

    def info(self) -> dict:
        return self.request("miIO.info", [])

    def get_props(self, items: list[tuple[int, int]]) -> list[dict]:
        """items 为 [(siid, piid), ...]"""
        params = [{"did": self.did, "siid": s, "piid": p} for s, p in items] if self.did else \
                 [{"siid": s, "piid": p} for s, p in items]
        return self.request("get_properties", params)

    def set_props(self, items: list[tuple[int, int, Any]]) -> list[dict]:
        """items 为 [(siid, piid, value), ...]"""
        params = [{"did": self.did, "siid": s, "piid": p, "value": v} for s, p, v in items] if self.did else \
                 [{"siid": s, "piid": p, "value": v} for s, p, v in items]
        return self.request("set_properties", params)

    def action(self, siid: int, aiid: int, args: list | None = None) -> Any:
        params = {"siid": siid, "aiid": aiid}
        if self.did:
            params["did"] = self.did
        if args:
            params["in"] = args
        return self.request("action", params)
