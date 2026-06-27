"""串口后台收发线程。

负责：
- 扫描可用串口
- 打开 / 关闭串口
- 后台线程持续接收数据，通过回调回传给 UI（主线程）
- 发送数据（支持 ASCII / HEX；自动追加 CRLF 选项；透传 +++ 特殊处理）

与 UI 解耦：所有跨线程回调通过 tkinter 的 ``after`` 机制投递到主线程，
``SerialManager`` 不直接操作 widget，只产出数据和状态。
"""
from __future__ import annotations

import threading
import time
import logging
from dataclasses import dataclass
from typing import Callable, Optional

import serial  # pyserial
from serial.tools import list_ports

logger = logging.getLogger(__name__)

# 数据回调签名：(data: bytes, timestamp: float) -> None
DataCallback = Callable[[bytes, float], None]
# 状态回调签名：(connected: bool, message: str) -> None
StateCallback = Callable[[bool, str], None]


@dataclass
class PortInfo:
    """串口简要信息。"""
    device: str
    description: str
    hwid: str

    def __str__(self) -> str:
        return f"{self.device} - {self.description}"


def list_available_ports() -> list[PortInfo]:
    """枚举本机可用串口。"""
    ports: list[PortInfo] = []
    for p in list_ports.comports():
        ports.append(PortInfo(device=p.device, description=p.description, hwid=p.hwid))
    return ports


class SerialManager:
    """串口管理器：后台线程接收 + 同步发送。

    使用方法：
        mgr = SerialManager(on_data=cb1, on_state=cb2)
        mgr.open("COM3", 115200)
        ...
        mgr.send_ascii("AT")          # 自动追加 \\r\\n
        mgr.send_raw(b"AT\\r\\n")     # 原样发送
        mgr.send_hex("1A")            # 发送十六进制
        mgr.close()
    """

    def __init__(
        self,
        on_data: Optional[DataCallback] = None,
        on_state: Optional[StateCallback] = None,
    ) -> None:
        self._serial: Optional[serial.Serial] = None
        self._rx_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._on_data = on_data
        self._on_state = on_state
        self._connected = False

    # ------------------------------------------------------------------ #
    # 属性
    # ------------------------------------------------------------------ #
    @property
    def is_connected(self) -> bool:
        return self._connected

    # ------------------------------------------------------------------ #
    # 状态通知
    # ------------------------------------------------------------------ #
    def _notify_state(self, connected: bool, message: str) -> None:
        self._connected = connected
        if self._on_state:
            try:
                self._on_state(connected, message)
            except Exception:  # noqa: BLE001  回调异常不应影响收发线程
                logger.exception("on_state 回调异常")

    def _notify_data(self, data: bytes) -> None:
        if data and self._on_data:
            try:
                self._on_data(data, time.time())
            except Exception:  # noqa: BLE001
                logger.exception("on_data 回调异常")

    # ------------------------------------------------------------------ #
    # 打开 / 关闭
    # ------------------------------------------------------------------ #
    def open(
        self,
        port: str,
        baudrate: int = 115200,
        bytesize: int = serial.EIGHTBITS,
        parity: str = serial.PARITY_NONE,
        stopbits: float = serial.STOPBITS_ONE,
        timeout: float = 0.2,
    ) -> bool:
        """打开串口并启动接收线程。成功返回 True。"""
        if self._connected:
            self._notify_state(True, "串口已打开，无需重复操作")
            return True
        try:
            self._serial = serial.Serial(
                port=port,
                baudrate=baudrate,
                bytesize=bytesize,
                parity=parity,
                stopbits=stopbits,
                timeout=timeout,
                write_timeout=2.0,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("打开串口失败: %s", port)
            self._serial = None
            self._notify_state(False, f"打开失败: {exc}")
            return False

        self._stop_event.clear()
        self._rx_thread = threading.Thread(
            target=self._rx_loop, name="SerialRx", daemon=True
        )
        self._rx_thread.start()
        self._notify_state(True, f"已连接 {port} @ {baudrate}")
        return True

    def close(self) -> None:
        """关闭串口并停止接收线程。"""
        self._stop_event.set()
        with self._lock:
            ser, self._serial = self._serial, None
        if ser is not None:
            try:
                if ser.is_open:
                    ser.close()
            except Exception:  # noqa: BLE001
                logger.exception("关闭串口异常")
        if self._rx_thread is not None:
            self._rx_thread.join(timeout=1.0)
            self._rx_thread = None
        self._notify_state(False, "已断开")

    # ------------------------------------------------------------------ #
    # 接收循环
    # ------------------------------------------------------------------ #
    def _rx_loop(self) -> None:
        """后台线程：循环读取并回传数据。"""
        logger.debug("接收线程启动")
        while not self._stop_event.is_set():
            ser = self._serial
            if ser is None:
                break
            try:
                # 一次读取若干字节（pyserial 用 timeout 控制等待）
                size = ser.in_waiting or 1
                data = ser.read(size)
            except Exception as exc:  # noqa: BLE001  串口异常断开
                logger.exception("接收异常，串口将关闭")
                self._notify_state(False, f"接收异常: {exc}")
                # 尝试清理句柄（但不在接收线程里 close，交由 UI 再次 close）
                with self._lock:
                    self._serial = None
                break
            if data:
                self._notify_data(data)
        logger.debug("接收线程退出")

    # ------------------------------------------------------------------ #
    # 发送
    # ------------------------------------------------------------------ #
    def send_raw(self, data: bytes) -> bool:
        """原样发送字节。返回是否成功。"""
        if not self._connected or self._serial is None:
            self._notify_state(False, "未连接，无法发送")
            return False
        try:
            with self._lock:
                self._serial.write(data)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.exception("发送失败")
            self._notify_state(self._connected, f"发送失败: {exc}")
            return False

    def send_ascii(self, text: str, append_crlf: bool = True) -> bool:
        """发送文本。``append_crlf=True`` 时自动追加 \\r\\n（AT 指令所需）。"""
        if append_crlf and not text.endswith("\r\n"):
            text = text + "\r\n"
        return self.send_raw(text.encode("ascii", errors="replace"))

    def send_hex(self, hex_text: str) -> bool:
        """发送十六进制字符串（忽略空格）。"""
        cleaned = "".join(hex_text.split())
        if not cleaned:
            return False
        try:
            data = bytes.fromhex(cleaned)
        except ValueError as exc:
            self._notify_state(self._connected, f"HEX 格式错误: {exc}")
            return False
        return self.send_raw(data)

    def send_passthrough_exit(self) -> bool:
        """透传退出：发送 ``+++``（无回车换行）。

        见手册 5.4.6：该指令结尾无结束符。
        """
        return self.send_raw(b"+++")