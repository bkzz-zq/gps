"""DX-CT511N 调试台主窗口。

布局：
- 顶部串口栏（端口/波特率/开关/状态）
- 左侧：Notebook（控制台 / GNSS）
- 右侧：AT 快捷指令面板（分类滚动按钮）

控制台：接收显示(ASCII/HEX)、发送(ASCII/HEX/定时)、清屏、保存日志
GNSS：GPS 开关、AT+GPSST 手动查询、定时轮询、+GPSST 结构化展示

所有串口线程回调通过 Tk after() 投递到主线程。
"""
from __future__ import annotations

import datetime
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from .serial_worker import SerialManager, list_available_ports
from .at_commands import ATCommand, all_groups
from . import parsers


BAUDRATES = [9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600]


class MainWindow:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("DX-CT511N 4G+GNSS 调试台")
        self.root.geometry("1080x680")
        self.root.minsize(880, 560)

        self.serial = SerialManager(on_data=self._on_data, on_state=self._on_state)
        self._line_buf = ""        # 行缓冲，用于按行解析
        self._log_path: str | None = None
        self._poll_after: str | None = None  # GNSS 轮询 after id
        self._timer_after: str | None = None  # 定时发送 after id

        self._build_ui()

    # ----------------------------- UI 构建 ----------------------------- #
    def _build_ui(self) -> None:
        self._build_serial_bar()
        body = ttk.Frame(self.root)
        body.pack(fill="both", expand=True, padx=6, pady=4)

        # 左：控制台/GNSS 标签
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        self.nb = ttk.Notebook(left)
        self.nb.pack(fill="both", expand=True)
        self._build_console_tab(self.nb)
        self._build_gnss_tab(self.nb)

        # 右：AT 指令面板
        right = ttk.Frame(body, width=260)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        self._build_at_panel(right)

    def _build_serial_bar(self) -> None:
        bar = ttk.LabelFrame(self.root, text="串口")
        bar.pack(fill="x", padx=6, pady=4)

        ttk.Label(bar, text="端口:").grid(row=0, column=0, padx=4, pady=4, sticky="e")
        self.port_var = tk.StringVar()
        self.port_cb = ttk.Combobox(bar, textvariable=self.port_var, width=24, state="readonly")
        self.port_cb.grid(row=0, column=1, padx=4, pady=4)
        ttk.Button(bar, text="刷新", command=self.refresh_ports).grid(row=0, column=2, padx=4)

        ttk.Label(bar, text="波特率:").grid(row=0, column=3, padx=4, sticky="e")
        self.baud_var = tk.IntVar(value=115200)
        ttk.Combobox(bar, textvariable=self.baud_var, values=BAUDRATES, width=8, state="readonly").grid(row=0, column=4, padx=4)

        self.connect_btn = ttk.Button(bar, text="打开串口", command=self.toggle_connect)
        self.connect_btn.grid(row=0, column=5, padx=8)

        self.status_var = tk.StringVar(value="未连接")
        ttk.Label(bar, textvariable=self.status_var, foreground="#555").grid(row=0, column=6, padx=8, sticky="w")
        self.refresh_ports()

    # ---- 控制台标签 ----
    def _build_console_tab(self, parent) -> None:
        tab = ttk.Frame(parent)
        parent.add(tab, text="控制台")

        top = ttk.Frame(tab)
        top.pack(fill="x", padx=4, pady=4)
        self.show_hex_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="HEX显示", variable=self.show_hex_var, command=self._toggle_display).pack(side="left")
        ttk.Button(top, text="清屏", command=self.clear_console).pack(side="left", padx=4)
        ttk.Button(top, text="保存日志", command=self.save_log).pack(side="left")

        self.console_text = tk.Text(tab, wrap="none", state="disabled")
        self.console_text.pack(fill="both", expand=True, padx=4, pady=4)
        sb = ttk.Scrollbar(tab, command=self.console_text.yview)
        self.console_text.configure(yscrollcommand=sb.set)

        # 发送区
        sf = ttk.LabelFrame(tab, text="发送")
        sf.pack(fill="x", padx=4, pady=4)
        self.send_hex_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(sf, text="HEX发送", variable=self.send_hex_var).pack(side="left")
        self.crlf_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(sf, text="追加CRLF", variable=self.crlf_var).pack(side="left", padx=4)

        ttk.Label(sf, text="定时(ms,0=关):").pack(side="left", padx=4)
        self.timer_var = tk.IntVar(value=0)
        ttk.Entry(sf, textvariable=self.timer_var, width=6).pack(side="left")

        self.send_entry = ttk.Entry(sf)
        self.send_entry.pack(side="left", fill="x", expand=True, padx=4)
        self.send_entry.bind("<Return>", lambda e: self.do_send())
        ttk.Button(sf, text="发送", command=self.do_send).pack(side="left")

    # ---- GNSS 标签 ----
    def _build_gnss_tab(self, parent) -> None:
        tab = ttk.Frame(parent)
        parent.add(tab, text="GNSS(GPSST)")

        bf = ttk.Frame(tab)
        bf.pack(fill="x", padx=4, pady=4)
        ttk.Button(bf, text="打开GPS", command=lambda: self._send_cmd(ATCommand("", "AT+MGPSC=1", ""))).pack(side="left")
        ttk.Button(bf, text="关闭GPS", command=lambda: self._send_cmd(ATCommand("", "AT+MGPSC=0", ""))).pack(side="left", padx=4)
        ttk.Button(bf, text="查询定位(AT+GPSST)", command=lambda: self._send_cmd(ATCommand("", "AT+GPSST", ""))).pack(side="left")

        pf = ttk.Frame(tab)
        pf.pack(fill="x", padx=4, pady=4)
        ttk.Label(pf, text="定时轮询间隔(ms, 0=关):").pack(side="left")
        self.poll_var = tk.IntVar(value=0)
        ttk.Entry(pf, textvariable=self.poll_var, width=6).pack(side="left", padx=4)
        ttk.Button(pf, text="应用", command=self._apply_poll).pack(side="left")

        info = ttk.LabelFrame(tab, text="定位信息 (+GPSST)")
        info.pack(fill="both", expand=True, padx=4, pady=4)
        self.gps_rows: dict[str, tk.Label] = {}
        labels = ["定位状态", "module_status", "经度", "纬度", "高度", "对地速度", "可见卫星数", "定位卫星数"]
        for i, name in enumerate(labels):
            ttk.Label(info, text=name).grid(row=i, column=0, sticky="w", padx=6, pady=2)
            lab = ttk.Label(info, text="-", width=24)
            lab.grid(row=i, column=1, sticky="w", padx=6, pady=2)
            self.gps_rows[name] = lab

    # ---- AT 指令面板 ----
    def _build_at_panel(self, parent) -> None:
        ttk.Label(parent, text="AT 快捷指令", font=("", 10, "bold")).pack(pady=4)
        canvas = tk.Canvas(parent, highlightthickness=0)
        sc = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=sc.set)
        canvas.pack(side="left", fill="both", expand=True)
        sc.pack(side="right", fill="y")

        for gname, cmds in all_groups():
            ttk.Label(inner, text=f"—— {gname} ——", foreground="#0a7").pack(anchor="w", padx=4, pady=(8, 2))
            for c in cmds:
                b = ttk.Button(inner, text=c.name, width=22, command=lambda c=c: self._send_cmd(c))
                b.pack(anchor="w", padx=4, pady=1)
                # 鼠标悬停提示
                try:
                    create_tooltip = getattr(self, "_tooltip", None)
                except Exception:
                    create_tooltip = None

    # ----------------------------- 串口 ----------------------------- #
    def refresh_ports(self) -> None:
        ports = list_available_ports()
        vals = [p.device for p in ports]
        self.port_cb.configure(values=vals)
        if vals and not self.port_var.get():
            self.port_var.set(vals[0])

    def toggle_connect(self) -> None:
        if self.serial.is_connected:
            self.serial.close()
        else:
            port = self.port_var.get()
            if not port:
                messagebox.showwarning("提示", "请先选择串口")
                return
            self.serial.open(port, self.baud_var.get())

    def _on_state(self, connected: bool, msg: str) -> None:
        self.root.after(0, self._ui_state, connected, msg)

    def _ui_state(self, connected: bool, msg: str) -> None:
        self.connect_btn.configure(text="关闭串口" if connected else "打开串口")
        self.status_var.set(("● 已连接 " if connected else "○ 未连接 ") + msg)

    # ----------------------------- 数据 ----------------------------- #
    def _on_data(self, data: bytes, ts: float) -> None:
        # 后台线程 → 投递主线程
        self.root.after(0, self._ui_data, data, ts)

    def _ui_data(self, data: bytes, ts: float) -> None:
        # 显示
        if self.show_hex_var.get():
            text = " ".join(f"{b:02X}" for b in data) + " "
        else:
            text = data.decode("ascii", errors="replace")
        self._append(text)
        # 日志
        self._log(data, is_recv=True)
        # 按行解析（仅 ASCII 模式）
        if not self.show_hex_var.get():
            self._line_buf += data.decode("ascii", errors="replace")
            while "\n" in self._line_buf:
                line, self._line_buf = self._line_buf.split("\n", 1)
                self._parse_line(line)

    def _parse_line(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        st = parsers.parse_gpsst(line)
        if st:
            self._update_gps(st)
            return
        # CSQ/CEREG 暂不强制刷新面板（已在控制台显示）

    def _update_gps(self, st) -> None:
        for name, val in st.as_rows():
            lab = self.gps_rows.get(name)
            if lab is not None:
                lab.configure(text=val)
        # 定位状态高亮
        fix = self.gps_rows.get("定位状态")
        if fix is not None:
            fix.configure(foreground="#0a7" if st.fix_status == 1 else "#c33")

    # ----------------------------- 发送 ----------------------------- #
    def do_send(self) -> None:
        text = self.send_entry.get()
        if not text:
            return
        ok = self._send_raw(text, hex_mode=self.send_hex_var.get(), crlf=self.crlf_var.get())
        if ok:
            self._log(text.encode("ascii", errors="replace"), is_recv=False)
            # 定时重发
            interval = self.timer_var.get()
            if interval and interval > 0:
                if self._timer_after:
                    self.root.after_cancel(self._timer_after)
                self._timer_after = self.root.after(interval, self.do_send)

    def _send_raw(self, text: str, hex_mode: bool, crlf: bool) -> bool:
        if hex_mode:
            return self.serial.send_hex(text)
        return self.serial.send_ascii(text, append_crlf=crlf)

    def _send_cmd(self, cmd: ATCommand) -> None:
        """供 AT 面板/GNSS 按钮调用。"""
        if cmd.type == "hex":
            ok = self.serial.send_hex(cmd.cmd)
        elif cmd.type == "raw":
            ok = self.serial.send_raw(cmd.cmd.encode("ascii"))
        else:
            ok = self.serial.send_ascii(cmd.cmd, append_crlf=True)
        if ok:
            self._log((cmd.cmd + "\r\n").encode("ascii", errors="replace"), is_recv=False)

    # ----------------------------- GNSS 轮询 ----------------------------- #
    def _apply_poll(self) -> None:
        interval = self.poll_var.get()
        if self._poll_after:
            try:
                self.root.after_cancel(self._poll_after)
            except Exception:
                pass
            self._poll_after = None
        if interval and interval > 0:
            self._poll_loop(interval)

    def _poll_loop(self, interval: int) -> None:
        if self.serial.is_connected:
            self._send_cmd(ATCommand("", "AT+GPSST", ""))
        self._poll_after = self.root.after(interval, lambda: self._poll_loop(interval))

    # ----------------------------- 控制台工具 ----------------------------- #
    def _append(self, text: str) -> None:
        self.console_text.configure(state="normal")
        self.console_text.insert("end", text)
        self.console_text.see("end")
        # 限制最大行数，避免内存膨胀
        lines = int(self.console_text.index("end-1c").split(".")[0])
        if lines > 5000:
            self.console_text.delete("1.0", f"{lines-5000}.0")
        self.console_text.configure(state="disabled")

    def _toggle_display(self) -> None:
        # 切换显示模式时仅影响后续数据（历史不改写）
        pass

    def clear_console(self) -> None:
        self.console_text.configure(state="normal")
        self.console_text.delete("1.0", "end")
        self.console_text.configure(state="disabled")
        self._line_buf = ""

    def save_log(self) -> None:
        path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")],
            initialfile=f"dxct511n_{datetime.datetime.now():%Y%m%d_%H%M%S}.txt",
        )
        if not path:
            return
        data = self.console_text.get("1.0", "end")
        with open(path, "w", encoding="utf-8") as f:
            f.write(data)
        messagebox.showinfo("已保存", path)

    def _log(self, data: bytes, is_recv: bool) -> None:
        """写入日志文件（如果已设置）。此处简化：保存按钮已整体导出，运行期不另写。"""
        return

    # ----------------------------- 生命周期 ----------------------------- #
    def run(self) -> None:
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.mainloop()

    def on_close(self) -> None:
        try:
            self.serial.close()
        finally:
            self.root.destroy()