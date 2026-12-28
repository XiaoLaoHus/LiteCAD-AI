#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 XiaoLaoHus
# SPDX-License-Identifier: MIT

"""LiteCAD-AI 原生 Qt GUI 启动器（仅使用 Python 标准库，不改 JSON CLI 协议）。"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

import prepare_mitcad

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EXTRACT_DIR = Path(prepare_mitcad.EXTRACT_DIR)

_DEFAULT_PROJECT_ROOT = PROJECT_ROOT
_DEFAULT_VERSION_FILE = PROJECT_ROOT / "VERSION"
_DEFAULT_EXTRACT_DIR = EXTRACT_DIR
VERSION_FILE = _DEFAULT_VERSION_FILE

READY_TIMEOUT = 30.0
READY_POLL_INTERVAL = 0.1
PLUGIN_STYLE_NAME = "LiteCAD"


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(errors="backslashreplace")
            except (OSError, ValueError, TypeError):
                pass


def _version_path() -> Path:
    if Path(VERSION_FILE) != _DEFAULT_VERSION_FILE:
        return Path(VERSION_FILE)
    return Path(PROJECT_ROOT) / "VERSION"


def _extract_path() -> Path:
    if Path(EXTRACT_DIR) != _DEFAULT_EXTRACT_DIR:
        return Path(EXTRACT_DIR)
    rel = Path(_DEFAULT_EXTRACT_DIR).relative_to(_DEFAULT_PROJECT_ROOT)
    return Path(PROJECT_ROOT) / rel


def read_version() -> str:
    text = _version_path().read_text(encoding="utf-8-sig").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", text):
        raise RuntimeError(f"根目录 VERSION 内容无效（须为 数字.数字[.数字]）：{text!r}")
    return text


def runtime_exe() -> Path:
    return (_extract_path() / "mitcad-0.97.0-windows-x64" / "bin" / "mitcad.exe").resolve()


def plugin_root() -> Path:
    return (Path(PROJECT_ROOT) / "local" / "desktop" / "plugins").resolve()


def theme_dll_path() -> Path:
    return plugin_root() / "styles" / "LiteCadStyle.dll"


def settings_dir() -> Path:
    return (Path(PROJECT_ROOT) / "local" / "desktop" / "settings").resolve()


def desktop_state_dir() -> Path:
    return (Path(PROJECT_ROOT) / "local" / "desktop").resolve()


def build_script() -> Path:
    return (Path(PROJECT_ROOT) / "desktop" / "build.ps1").resolve()


def run_build(qt_root: str | None) -> int:
    script = build_script()
    if not script.is_file():
        print(f"找不到构建脚本：{script}", file=sys.stderr, flush=True)
        return 1
    cmd = [
        "powershell.exe",
        "-NoLogo",
        "-NoProfile",
        "-File",
        str(script),
    ]
    if qt_root:
        cmd += ["-QtRoot", str(Path(qt_root).expanduser().resolve())]
    try:
        completed = subprocess.run(cmd, shell=False)
    except OSError as exc:
        print(f"无法启动 PowerShell 执行构建脚本：{exc}", file=sys.stderr, flush=True)
        return 1
    return int(completed.returncode)


def _prefer_npm_native_codex(env: dict[str, str]) -> None:
    if os.name != "nt":
        return
    found = shutil.which("codex", path=env.get("PATH", ""))
    if not found:
        return
    shim = Path(found)
    if not shim.is_absolute() or shim.name.lower() not in ("codex.cmd", "codex.bat"):
        return
    native_exe = shim.parent / (
        "node_modules/@openai/codex/node_modules/@openai/codex-win32-x64"
        "/vendor/x86_64-pc-windows-msvc/bin/codex.exe"
    )
    if not native_exe.is_file():
        return
    old_path = env.get("PATH", "")
    env["PATH"] = f"{native_exe.parent}{os.pathsep}{old_path}" if old_path else str(native_exe.parent)


def build_child_env(
    version: str,
    ready_path: Path,
    settings_path: Path,
    plugins_path: Path,
) -> dict[str, str]:
    env = os.environ.copy()
    env["QT_PLUGIN_PATH"] = str(Path(plugins_path).resolve())
    env["LITECAD_VERSION"] = version
    env["MITCAD_SETTINGS_DIR"] = str(Path(settings_path).resolve())
    env["MITCAD_NO_UPDATE_CHECK"] = "1"
    env["QT_STYLE_OVERRIDE"] = PLUGIN_STYLE_NAME
    env["LITECAD_READY_FILE"] = str(Path(ready_path).resolve())
    _prefer_npm_native_codex(env)
    return env


def _wait_for_ready(proc, ready_path: Path, expected_version: str, timeout: float):
    deadline = time.monotonic() + timeout
    while True:
        rc = proc.poll()
        if rc is not None:
            return (
                False,
                rc,
                f"MitCad 图形进程在主题插件就绪前退出（退出码 {rc}）。"
                "请检查上方进程输出，确认 Qt 平台插件与 LiteCAD 主题插件能否加载。",
            )
        try:
            if ready_path.is_file() and ready_path.stat().st_size > 0:
                content = ready_path.read_text(encoding="utf-8-sig").strip()
                if content == expected_version:
                    return True, None, ""
        except (OSError, UnicodeError, ValueError):
            pass
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return (
                False,
                None,
                f"等待 Qt 主题插件就绪超时（{timeout:g} 秒）。插件未写入匹配的版本号 "
                f"{expected_version!r}，可能未加载、被 Qt 拒绝或版本不一致；进程保持运行，未强制结束。",
            )
        time.sleep(min(READY_POLL_INTERVAL, remaining))


def _print_runtime_guidance(exe: Path, qt_core: Path, missing_qt_core: bool) -> None:
    print(f"未找到可用的本地 MitCad GUI 运行时：{exe}", file=sys.stderr)
    if missing_qt_core:
        print(f"同时缺少相邻的 Qt6Core.dll：{qt_core}", file=sys.stderr)
    print("请先在项目根目录的 PowerShell 中手动运行准备脚本（启动器本身不下载、不修改上游）：", file=sys.stderr)
    print("  python tools/prepare_mitcad.py", file=sys.stderr)
    print(
        f"准备脚本会把官方 MitCad 0.97.0 便携包解压到 local/runtime 下的 EXTRACT_DIR，"
        f"期望 GUI 位于 {exe}，且同目录存在非损坏的 Qt6Core.dll；请勿混用其他版本 Qt 的 DLL。",
        file=sys.stderr,
        flush=True,
    )


def _print_plugin_guidance(theme_dll: Path, reason: str) -> None:
    print(f"主题插件不可用（{reason}）：{theme_dll}", file=sys.stderr)
    print("请先构建非空的 LiteCadStyle.dll（需要 Qt 6.10.0 msvc2022_64 与已配置好的 MSVC x64 开发命令行环境）：", file=sys.stderr)
    print('  python tools/desktop.py --build --qt-root "C:\\Qt\\6.10.0\\msvc2022_64"', file=sys.stderr)
    print("或先设置环境变量 QT_ROOT_DIR 指向 Qt 6.10.0 msvc2022_64，再运行：", file=sys.stderr)
    print("  python tools/desktop.py --build", file=sys.stderr)
    print("也可直接执行：powershell -File desktop/build.ps1 -QtRoot <Qt目录>", file=sys.stderr)
    print(f"构建产物必须输出为非空文件：{theme_dll}", file=sys.stderr, flush=True)


def launch(model: str | Path | None = None, wait: bool = False, timeout: float | None = None) -> int:
    model_path = None
    if model is not None:
        try:
            model_path = Path(model).expanduser().resolve()
        except (OSError, ValueError) as exc:
            print(f"模型路径无效：{model!r}（{exc}）", file=sys.stderr, flush=True)
            return 2
        if not model_path.is_file():
            print(f"模型文件不存在或不是普通文件：{model_path}", file=sys.stderr, flush=True)
            return 2

    try:
        version = read_version()
    except (OSError, UnicodeError, RuntimeError) as exc:
        print(f"读取根目录 VERSION 失败：{exc}", file=sys.stderr, flush=True)
        return 1

    exe = runtime_exe()
    qt_core = exe.parent / "Qt6Core.dll"
    if not exe.is_file():
        _print_runtime_guidance(exe, qt_core, False)
        return 1
    if not qt_core.is_file():
        _print_runtime_guidance(exe, qt_core, True)
        return 1

    theme_dll = theme_dll_path()
    theme_size = -1
    try:
        if theme_dll.is_file():
            theme_size = theme_dll.stat().st_size
    except OSError:
        theme_size = -1
    if theme_size < 0:
        _print_plugin_guidance(theme_dll, "文件不存在")
        return 1
    if theme_size == 0:
        _print_plugin_guidance(theme_dll, "文件为空（0 字节）")
        return 1

    settings_path = settings_dir()
    state_dir = desktop_state_dir()
    try:
        settings_path.mkdir(parents=True, exist_ok=True)
        state_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"无法创建本地设置或状态目录：{exc}", file=sys.stderr, flush=True)
        return 1

    try:
        ready_tmp = tempfile.TemporaryDirectory(prefix=".litecad-ready-", dir=str(state_dir))
    except OSError as exc:
        print(f"无法创建唯一的临时就绪目录：{exc}", file=sys.stderr, flush=True)
        return 1
    ready_path = Path(ready_tmp.name).resolve() / "ready.txt"

    cmd = [str(exe), "-style", PLUGIN_STYLE_NAME]
    if model_path is not None:
        cmd += ["--open", str(model_path)]
    child_env = build_child_env(version, ready_path, settings_path, plugin_root())

    try:
        try:
            proc = subprocess.Popen(cmd, env=child_env, shell=False)
        except OSError as exc:
            print(f"启动 MitCad GUI 失败：{exc}（程序：{exe}）", file=sys.stderr, flush=True)
            return 1

        wait_seconds = READY_TIMEOUT if timeout is None else timeout
        ok, exit_code, err = _wait_for_ready(proc, ready_path, version, wait_seconds)
        if not ok:
            print(f"LiteCAD-AI 启动失败：{err}", file=sys.stderr, flush=True)
            if exit_code is not None and exit_code != 0:
                return int(exit_code)
            return 1

        if wait:
            try:
                return int(proc.wait())
            except KeyboardInterrupt:
                print("收到中断，图形界面进程保持运行，未强制结束。", file=sys.stderr, flush=True)
                return 130

        print(f"LiteCAD-AI {version} 图形界面已就绪（主题插件已确认）。", file=sys.stderr, flush=True)
        return 0
    finally:
        try:
            ready_tmp.cleanup()
        except OSError:
            pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="desktop.py",
        description="LiteCAD-AI 原生 Qt GUI 启动器（桌面版本读取根目录 VERSION；JSON CLI 协议保持 0.3）。",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--version", action="store_true", help="打印桌面版本并退出（无需本地运行时或插件）")
    group.add_argument("--build", action="store_true", help="仅构建 LiteCadStyle 主题插件并退出")
    parser.add_argument(
        "--qt-root",
        metavar="PATH",
        default=None,
        help="Qt 6.10.0 msvc2022_64 根目录（配合 --build 使用；省略时由脚本读取 QT_ROOT_DIR）",
    )
    parser.add_argument("--wait", action="store_true", help="插件就绪后等待图形界面退出并传递退出码")
    parser.add_argument("model", nargs="?", default=None, metavar="MODEL", help="可选：要打开的现有模型文件路径")
    return parser


def main(argv=None) -> int:
    _configure_stdio()
    args = build_parser().parse_args(argv)
    if args.version:
        try:
            print(read_version())
            return 0
        except (OSError, UnicodeError, RuntimeError) as exc:
            print(f"读取桌面版本失败：{exc}", file=sys.stderr, flush=True)
            return 1
    if args.build:
        return run_build(args.qt_root)
    if args.qt_root is not None:
        print("参数错误：--qt-root 只能与 --build 一起使用。", file=sys.stderr, flush=True)
        return 2
    return launch(args.model, wait=args.wait)


if __name__ == "__main__":
    raise SystemExit(main())
