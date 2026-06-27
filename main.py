"""DX-CT511N 4G + GNSS 调试台 入口。

运行：
    python main.py
"""
from __future__ import annotations

import logging
import sys


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    # 仅在 app 包可导入时启动
    try:
        from app.main_window import MainWindow
    except ImportError as exc:
        logging.error("无法导入 app 包，请在本项目根目录运行: %s", exc)
        sys.exit(1)

    app = MainWindow()
    app.run()


if __name__ == "__main__":
    main()