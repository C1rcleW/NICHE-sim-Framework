"""实验脚本的控制台编码保护。

在中文 Windows 默认 GBK 控制台下，进度表里的 ``✓/✗`` 与 ``R²`` 会触发
``UnicodeEncodeError``；这里只调整 stdio 编码，不改变任何实验计算或 JSON/PNG。
"""
from __future__ import annotations

import contextlib
import sys


def configure_console() -> None:
    """把 stdout/stderr 切到 UTF-8（无法切时至少不因不可编码字符崩溃）。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            with contextlib.suppress(ValueError, OSError):
                reconfigure(errors="replace")
