"""DX-CT511 / DX-CT511N AT 指令库（快捷按钮定义）。

依据《DX-CT511&CT511N_串口UART_应用指导 V2.2》整理。
每条指令包含：
- name:  按钮显示名称
- cmd:   发送的 AT 指令（不含 CRLF，由发送层追加；需要交互/特殊发送的在 type 中标注）
- desc:  说明
- type:  发送类型
    - "ascii"   普通 AT 指令（自动追加 \\r\\n）
    - "hex"     十六进制发送（如数据结束符 1A）
    - "raw"     原样发送（如透传退出 +++，不加 CRLF）
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

SendType = Literal["ascii", "hex", "raw"]


@dataclass(frozen=True)
class ATCommand:
    name: str
    cmd: str
    desc: str
    type: SendType = "ascii"


# ---------------------------------------------------------------------- #
# 基础指令（5.1）
# ---------------------------------------------------------------------- #
BASE_COMMANDS: list[ATCommand] = [
    ATCommand("测试 AT", "AT", "测试串口与模块连通性"),
    ATCommand("查询模块信息 ATI", "ATI", "制造商/型号/版本/IMEI"),
    ATCommand("查询波特率", "AT+IPR?", "查询当前串口波特率（默认 115200）"),
    ATCommand("查询 ICCID", "AT+ICCID", "查询 SIM 卡 ICCID（判断卡是否正常）"),
    ATCommand("重启模块", "AT+RESET", "软重启模块"),
    ATCommand("关闭回显", "ATE0", "关闭指令回显（默认开启）"),
    ATCommand("开启回显", "ATE1", "开启指令回显"),
    ATCommand("HEX 结束符 1A", "1A", "CIPSEND 未指定长度时的数据结束符", type="hex"),
]

# ---------------------------------------------------------------------- #
# 网络服务指令（5.2）
# ---------------------------------------------------------------------- #
NET_COMMANDS: list[ATCommand] = [
    ATCommand("查询注网状态", "AT+CEREG?", "查询网络注册状态（1/5=可上网）"),
    ATCommand("查询信号质量", "AT+CSQ", "查询 RSSI/BER（99=未知）"),
    ATCommand("查询 APN", "AT+QICSGP=1", "查询 cid=1 的 APN 配置"),
    ATCommand("开启数据网络", "AT+NETOPEN", "打开移动数据网络"),
    ATCommand("关闭数据网络", "AT+NETCLOSE", "关闭移动数据网络"),
    ATCommand("查询网络状态", "AT+NETOPEN?", "查询数据网络开关状态"),
    ATCommand("查询时间", "AT+CCLK?", "查询模块时间（默认 UTC）"),
    ATCommand("域名解析", "AT+MDNSGIP=", "查询域名 IP（例: =baidu.com）"),
    ATCommand("Ping", "AT+MPING=", "Ping 目标地址（例: =baidu.com,1）"),
]

# ---------------------------------------------------------------------- #
# 功耗指令（5.3）
# ---------------------------------------------------------------------- #
POWER_COMMANDS: list[ATCommand] = [
    ATCommand("查询休眠", "AT+SYSSLEEP?", "查询指令控制休眠状态"),
    ATCommand("不休眠", "AT+SYSSLEEP=0", "退出指令休眠"),
    ATCommand("进入休眠", "AT+SYSSLEEP=1", "进入指令休眠（降功耗）"),
    ATCommand("查询 DTR 休眠", "AT+CSCLK?", "查询硬件 DTR 休眠状态"),
    ATCommand("禁用 DTR", "AT+CSCLK=0", "禁用 DTR 控制休眠"),
    ATCommand("启用 DTR", "AT+CSCLK=1", "启用 DTR 控制休眠"),
]

# ---------------------------------------------------------------------- #
# GPS / GNSS 指令（5.7，仅 CT511N）
# ---------------------------------------------------------------------- #
GPS_COMMANDS: list[ATCommand] = [
    ATCommand("打开 GPS", "AT+MGPSC=1", "开启 GNSS 功能"),
    ATCommand("关闭 GPS", "AT+MGPSC=0", "关闭 GNSS 功能"),
    ATCommand("查询定位", "AT+GPSST", "查询定位信息（+GPSST 返回）"),
    ATCommand("AGNSS 下载", "AT+AGNSSGET=pos.asrmicro.com", "AGNSS 辅助数据下载（需联网）"),
    ATCommand("AGNSS 应用", "AT+AGNSSSET", "应用 AGNSS 辅助数据（快速定位）"),
]

# ---------------------------------------------------------------------- #
# 透传相关（5.4，特殊发送）
# ---------------------------------------------------------------------- #
PASSTHROUGH_COMMANDS: list[ATCommand] = [
    ATCommand("退出透传 +++", "+++", "退出透传模式（无回车换行）", type="raw"),
    ATCommand("进入透传 ATO", "ATO", "进入透传模式（需 CIPMODE=1）"),
    ATCommand("设 AT 模式", "AT+CIPMODE=0", "TCP/UDP 设为 AT 指令模式"),
    ATCommand("设透传模式", "AT+CIPMODE=1", "TCP/UDP 设为透传模式"),
    ATCommand("查询传输模式", "AT+CIPMODE?", "查询当前 TCP/UDP 传输模式"),
]


def all_groups() -> list[tuple[str, list[ATCommand]]]:
    """返回 (分组名, 指令列表) 序列，供 UI 渲染。"""
    return [
        ("基础", BASE_COMMANDS),
        ("网络", NET_COMMANDS),
        ("功耗", POWER_COMMANDS),
        ("GPS", GPS_COMMANDS),
        ("透传", PASSTHROUGH_COMMANDS),
    ]