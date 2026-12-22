#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""终端 ANSI 颜色支持。

约定（与用户要求一致）：
    grey   —— 极不重要的信息（帮助、说明、参考值）
    cyan   —— 重要信息（标题、关键结果、成功/达标提示）
    yellow —— 警告（冲突、不可行、超容差、数据异常提示）
    red    —— 错误（错误、失败、非法输入）

默认 auto 模式：仅在输出流是终端（TTY）且未设置 NO_COLOR 时着色；
重定向到文件/管道时自动关闭，保证日志与测试输出干净。
可用 set_color_mode("always"/"never") 或 CLI 的 --color 参数覆盖。
"""

from __future__ import annotations

import os
import sys

RESET = "\033[0m"

STYLES = {
    "grey": "\033[90m",    # 亮黑（灰）
    "cyan": "\033[36m",
    "yellow": "\033[33m",
    "red": "\033[31m",
}

_mode = "auto"
_vt_ready = False


def _enable_windows_vt():
    """在 Windows 控制台启用 ANSI 转义序列处理（失败时静默忽略）。"""
    global _vt_ready
    if _vt_ready or os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        handle_err = kernel32.GetStdHandle(-12)  # STD_ERROR_HANDLE
        if kernel32.GetConsoleMode(handle_err, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle_err, mode.value | 0x0004)
    except Exception:
        pass
    _vt_ready = True


def set_color_mode(mode: str | None):
    """设置颜色模式：auto / always / never。"""
    global _mode
    value = (mode or "auto").lower()
    if value not in ("auto", "always", "never"):
        value = "auto"
    _mode = value
    if value != "never":
        _enable_windows_vt()


def get_color_mode() -> str:
    return _mode


def enabled(stream=None) -> bool:
    """当前输出流是否应着色。"""
    stream = sys.stdout if stream is None else stream
    if _mode == "always":
        return True
    if _mode == "never":
        return False
    if os.environ.get("NO_COLOR"):
        return False
    try:
        return bool(stream.isatty())
    except Exception:
        return False


def paint(text, kind: str | None, stream=None):
    """给 text 套上 kind 对应的 ANSI 颜色；未启用时原样返回。"""
    if not kind or kind not in STYLES:
        return text
    if not enabled(stream):
        return text
    return f"{STYLES[kind]}{text}{RESET}"


def grey(text, stream=None):
    return paint(text, "grey", stream)


def cyan(text, stream=None):
    return paint(text, "cyan", stream)


def yellow(text, stream=None):
    return paint(text, "yellow", stream)


def red(text, stream=None):
    return paint(text, "red", stream)
