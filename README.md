# DX-CT511N 4G + GNSS 调试台

针对 **深圳大夏龙雀 DX-CT511 / DX-CT511N**（4G CAT1 + GNSS 二合一模块）的 Python 调试软件。
基于 **Tkinter**（无需额外 GUI 依赖）+ **pyserial**，依据厂家《DX-CT511&CT511N 串口UART 应用指导 V2.2》定制。

## 功能

### 串口栏
- 自动扫描 / 刷新端口、波特率选择（默认 **115200,8,N,1**，与模块出厂默认一致）
- 一键打开 / 关闭，状态实时显示

### 控制台（标签页 1）
- 接收显示：**ASCII / HEX** 切换
- 手动发送：文本 / **HEX 发送** / 是否追加 **CRLF**（AT 指令默认追加 `\r\n`）
- **定时发送**（ms，0=关闭）
- 清屏、保存日志为文本文件（自动按时间命名）
- 大流量自动限行（>5000 行裁剪），防止卡顿

### GNSS（标签页 2）—— 基于 AT+GPSST 主动查询
> 按需求，**不使用 NMEA 流**，全部通过 `AT+GPSST` 主动查询定位。
- 一键：**打开 GPS**（`AT+MGPSC=1`）/ **关闭 GPS**（`AT+MGPSC=0`）/ **查询定位**（`AT+GPSST`）
- **定时轮询**：设置间隔（ms，0=关闭）后自动周期查询，持续刷新
- 自动解析 `+GPSST` 返回并结构化展示：定位状态、module_status、经度、纬度、高度、对地速度、可见/定位卫星数；定位成功时状态高亮

`+GPSST` 字段顺序（手册 V2.2）：
```
+GPSST:<定位状态>,<module_status>,<经度>,<高度>,<纬度>,<对地速度>,<可见卫星数>,<定位卫星数>
```

### AT 快捷指令面板（右侧，按手册分类）
- 基础：AT、ATI、AT+IPR?、AT+ICCID、AT+RESET、ATE0/1、HEX 结束符 1A
- 网络：AT+CEREG?、AT+CSQ、AT+QICSGP、AT+NETOPEN/CLOSE、AT+CCLK?、AT+MDNSGIP、AT+MPING
- 功耗：AT+SYSSLEEP、AT+CSCLK
- GPS：AT+MGPSC、AT+GPSST、AT+AGNSSGET、AT+AGNSSSET
- 透传：`+++`（无回车换行）/ ATO / AT+CIPMODE

## 运行环境

- Python 3.14+（已配置 `.venv`，Python 3.14.3）
- 依赖：`pyserial`（见 `requirements.txt`）

## 快速开始

1. 激活虚拟环境（任选其一）：
   - PowerShell：`.\.venv\Scripts\Activate.ps1`
   - CMD：`.\.venv\Scripts\activate.bat`
2. （可选）安装依赖：`pip install -r requirements.txt`
3. 启动：`python main.py`

或直接用虚拟环境的解释器运行，无需激活：
```
.\.venv\Scripts\python.exe main.py
```

## 硬件连接

- 模块的 **UART** 经 **USB 转串口**（如 CH340 / CP2102）接入电脑，在软件「端口」下拉中选择对应 COM 口。
- 默认串口参数：**115200 / 8 数据位 / 无校验 / 1 停止位**。

## 项目结构

```
gps/
├── main.py                 入口
├── requirements.txt        pyserial
├── README.md
└── app/
    ├── __init__.py
    ├── main_window.py      主窗口（串口栏 + 控制台/GNSS 标签 + AT 面板）
    ├── serial_worker.py    串口后台收发线程
    ├── at_commands.py      DX-CT511N 指令库（快捷按钮）
    └── parsers.py          +GPSST / +CSQ / +CEREG 解析
```

## 注意事项

- AT 指令默认开启回显（模块出厂默认），控制台会显示「回显指令 + 响应」。如需精简显示，可点右侧「关闭回显（ATE0）」。
- 透传相关：退出透传发 `+++`（本工具已按手册要求不加回车）；`AT+CIPSEND` 未指定长度时，数据结束后需发 HEX `1A`（右侧「HEX 结束符 1A」按钮）。
- `AT+GPSST` 首次定位需一定时间（冷启动较长），可先用 `AT+AGNSSGET` + `AT+AGNSSSET` 加速。
- 本工具不含 TCP/UDP/MQTT/HTTP 通信向导（后续可按需扩展）。
