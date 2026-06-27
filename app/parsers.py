"""响应 / URC 解析器。

解析模块返回的 ``+...`` 响应行，结构化供 UI 展示：
- +GPSST 定位信息（AT+GPSST 主动查询）
- +CSQ 信号质量
- +CEREG 网络注册状态

返回 None 表示无法识别/解析失败；所有解析均做容错。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class GpsStatus:
    """+GPSST 解析结果。

    手册 V2.2 字段顺序：
    +GPSST:<定位状态>,<module_status>,<经度>,<高度>,<纬度>,<对地速度>,<可见卫星数>,<定位卫星数>
    """
    raw: str
    fix_status: Optional[int] = None
    module_status: Optional[int] = None
    longitude: Optional[float] = None
    altitude: Optional[float] = None
    latitude: Optional[float] = None
    speed: Optional[float] = None
    sats_visible: Optional[int] = None
    sats_used: Optional[int] = None

    def as_rows(self) -> list[tuple[str, str]]:
        def fmt(v, suffix=""):
            return "-" if v is None else f"{v}{suffix}"
        return [
            ("定位状态", fmt(self.fix_status)),
            ("module_status", fmt(self.module_status)),
            ("经度", fmt(self.longitude, "°")),
            ("纬度", fmt(self.latitude, "°")),
            ("高度", fmt(self.altitude, " m")),
            ("对地速度", fmt(self.speed, " m/s")),
            ("可见卫星数", fmt(self.sats_visible)),
            ("定位卫星数", fmt(self.sats_used)),
        ]


def parse_gpsst(line: str) -> Optional[GpsStatus]:
    """解析 +GPSST:... 行。"""
    s = line.strip()
    if not s.upper().startswith("+GPSST"):
        return None
    body = s.split(":", 1)[1] if ":" in s else ""
    main = body.split(";", 1)[0]  # 卫星明细以 ";" 分隔
    parts = [p.strip() for p in main.split(",") if p.strip() != ""]
    if len(parts) < 2:
        return None

    def to_int(i):
        try:
            return int(float(parts[i]))
        except (IndexError, ValueError):
            return None

    def to_float(i):
        try:
            return float(parts[i])
        except (IndexError, ValueError):
            return None

    st = GpsStatus(raw=line)
    st.fix_status = to_int(0)
    st.module_status = to_int(1)
    if len(parts) > 2:
        st.longitude = to_float(2)
    if len(parts) > 3:
        st.altitude = to_float(3)
    if len(parts) > 4:
        st.latitude = to_float(4)
    if len(parts) > 5:
        st.speed = to_float(5)
    if len(parts) > 6:
        st.sats_visible = to_int(6)
    if len(parts) > 7:
        st.sats_used = to_int(7)
    return st


@dataclass
class CsqInfo:
    raw: str
    rssi: Optional[int] = None
    ber: Optional[int] = None

    @property
    def rssi_dbm(self) -> Optional[int]:
        if self.rssi is None:
            return None
        if self.rssi == 0:
            return -113
        if self.rssi == 1:
            return -111
        if 2 <= self.rssi <= 30:
            return -111 + (self.rssi - 1) * 2
        if self.rssi == 31:
            return -51
        return None


def parse_csq(line: str) -> Optional[CsqInfo]:
    s = line.strip()
    if not s.upper().startswith("+CSQ"):
        return None
    body = s.split(":", 1)[1] if ":" in s else ""
    parts = [p.strip() for p in body.split(",") if p.strip() != ""]
    if len(parts) < 2:
        return None
    try:
        return CsqInfo(raw=line, rssi=int(parts[0]), ber=int(parts[1]))
    except ValueError:
        return None


_CEREG_STAT_MAP = {
    0: "未注册(不搜索)",
    1: "已注册(本地)",
    2: "未注册(搜索中)",
    3: "注册被拒绝",
    4: "未知",
    5: "已注册(漫游)",
}


@dataclass
class CeregInfo:
    raw: str
    n: Optional[int] = None
    stat: Optional[int] = None
    extra: list[str] = field(default_factory=list)

    @property
    def stat_text(self) -> str:
        if self.stat is None:
            return "-"
        return _CEREG_STAT_MAP.get(self.stat, str(self.stat))

    @property
    def can_access_network(self) -> bool:
        return self.stat in (1, 5)


def parse_cereg(line: str) -> Optional[CeregInfo]:
    s = line.strip()
    if not s.upper().startswith("+CEREG"):
        return None
    body = s.split(":", 1)[1] if ":" in s else ""
    parts = [p.strip() for p in body.split(",") if p.strip() != ""]
    if not parts:
        return None
    ints = [int(p) for p in parts if re.fullmatch(r"-?\d+", p)]
    if not ints:
        return None
    info = CeregInfo(raw=line)
    if len(ints) == 1:
        info.stat = ints[0]
    else:
        info.n = ints[0]
        info.stat = ints[1]
        info.extra = parts[2:]
    return info


def is_ok(line: str) -> bool:
    return line.strip().upper() == "OK"


def is_error(line: str) -> bool:
    u = line.strip().upper()
    return u == "ERROR" or u.startswith("+CME ERROR") or u.startswith("+CMS ERROR")