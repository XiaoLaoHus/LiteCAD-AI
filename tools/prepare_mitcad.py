#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 XiaoLaoHus
# SPDX-License-Identifier: MIT

"""下载、校验并安全解压官方 MitCad Windows 便携包。"""

from __future__ import annotations

import hashlib
import http.client
import os
import shutil
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

URL = (
    "https://github.com/mitcad/Mitcad/releases/download/v0.97.0/"
    "mitcad-0.97.0-windows-x64.zip"
)
ARCHIVE_NAME = "mitcad-0.97.0-windows-x64.zip"
EXPECTED_SIZE = 605_615_741
EXPECTED_SHA256 = "dc6a497391686db77849c692b06ecd72aafa424f01152c4528574f6aebd91930"
MAX_ATTEMPTS = 3
TIMEOUT_SECONDS = 60
CHUNK_SIZE = 1024 * 1024
PROGRESS_INTERVAL = 0.5
MARKER_NAME = ".litecad-verified"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIR = PROJECT_ROOT / "local" / "runtime"
ARCHIVE_PATH = RUNTIME_DIR / ARCHIVE_NAME
EXTRACT_DIR = RUNTIME_DIR / f"mitcad-0.97.0-windows-x64-{EXPECTED_SHA256[:12]}"

WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_archive(path: Path) -> None:
    if not path.is_file():
        raise RuntimeError(f"压缩包不存在：{path}")
    size = path.stat().st_size
    if size != EXPECTED_SIZE:
        raise RuntimeError(f"压缩包大小不符：{size} != {EXPECTED_SIZE}")
    log("校验压缩包 SHA256 ...")
    actual = sha256_file(path)
    if actual != EXPECTED_SHA256:
        raise RuntimeError(f"压缩包 SHA256 不符：{actual}")


def download_once(target: Path) -> None:
    log(f"开始下载：{URL}")
    request = urllib.request.Request(
        URL,
        headers={
            "User-Agent": "LiteCAD-AI-prepare-mitcad/0.1",
            "Accept-Encoding": "identity",
        },
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        length_header = response.headers.get("Content-Length")
        if length_header is not None:
            try:
                content_length = int(length_header)
            except ValueError:
                content_length = None
            if content_length is not None and content_length != EXPECTED_SIZE:
                raise RuntimeError(
                    f"服务器返回内容长度不符：{content_length} != {EXPECTED_SIZE}"
                )

        downloaded = 0
        started = time.monotonic()
        next_report = started
        showed_progress = False
        with target.open("wb") as output:
            try:
                while True:
                    chunk = response.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    output.write(chunk)
                    downloaded += len(chunk)
                    if downloaded > EXPECTED_SIZE:
                        raise RuntimeError("下载内容超过预期大小")
                    now = time.monotonic()
                    if now >= next_report or downloaded == EXPECTED_SIZE:
                        elapsed = max(now - started, 0.001)
                        percent = downloaded / EXPECTED_SIZE * 100
                        speed = downloaded / elapsed / (1024 * 1024)
                        print(
                            f"\r下载进度 {percent:6.2f}% | "
                            f"{downloaded}/{EXPECTED_SIZE} 字节 | {speed:7.2f} MiB/s",
                            end="",
                            file=sys.stderr,
                            flush=True,
                        )
                        showed_progress = True
                        next_report = now + PROGRESS_INTERVAL
            finally:
                if showed_progress:
                    print(file=sys.stderr, flush=True)
    if downloaded != EXPECTED_SIZE:
        raise RuntimeError(f"下载不完整：{downloaded}/{EXPECTED_SIZE} 字节")


def get_verified_archive() -> Path:
    if ARCHIVE_PATH.exists():
        log(f"发现已有压缩包，校验后复用：{ARCHIVE_PATH}")
        try:
            verify_archive(ARCHIVE_PATH)
        except (OSError, RuntimeError) as exc:
            raise RuntimeError(
                f"已有压缩包未通过校验，拒绝覆盖：{ARCHIVE_PATH}（{exc}）"
            ) from exc
        return ARCHIVE_PATH

    fd, temp_name = tempfile.mkstemp(
        prefix=f".{ARCHIVE_NAME}.", suffix=".part", dir=RUNTIME_DIR
    )
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                download_once(temp_path)
                verify_archive(temp_path)
            except (
                OSError,
                urllib.error.URLError,
                http.client.HTTPException,
                RuntimeError,
            ) as exc:
                if attempt == MAX_ATTEMPTS:
                    raise RuntimeError(
                        f"下载失败（共尝试 {MAX_ATTEMPTS} 次）：{exc}"
                    ) from exc
                delay = attempt * 2
                log(f"第 {attempt}/{MAX_ATTEMPTS} 次尝试失败：{exc}；{delay} 秒后重试")
                time.sleep(delay)
                continue

            if ARCHIVE_PATH.exists():
                raise RuntimeError(f"目标文件已存在，拒绝覆盖：{ARCHIVE_PATH}")
            try:
                temp_path.rename(ARCHIVE_PATH)
            except FileExistsError as exc:
                raise RuntimeError(f"目标文件已存在，拒绝覆盖：{ARCHIVE_PATH}") from exc
            return ARCHIVE_PATH
        raise AssertionError("unreachable")
    finally:
        temp_path.unlink(missing_ok=True)


def locate_cli(root: Path) -> Path:
    root = root.resolve()
    matches: list[Path] = []
    for current, _dirs, files in os.walk(root):
        if Path(current).name.casefold() != "bin":
            continue
        for filename in files:
            if filename.casefold() == "mitcad-cli.exe":
                matches.append((Path(current) / filename).resolve())
    if (
        len(matches) != 1
        or not matches[0].is_file()
        or not matches[0].is_relative_to(root)
    ):
        raise RuntimeError(
            f"解压结果中应恰好存在一个有效的 bin/mitcad-cli.exe，实际找到 {len(matches)} 个"
        )
    return matches[0]


def safe_zip_parts(name: str) -> tuple[tuple[str, ...], bool]:
    normalized = name.replace("\\", "/")
    if not normalized or normalized.startswith("/"):
        raise RuntimeError(f"压缩包包含非法路径：{name!r}")
    is_dir = normalized.endswith("/")
    if is_dir:
        normalized = normalized[:-1]
    parts = normalized.split("/")
    if (
        not normalized
        or any(part in {"", ".", ".."} for part in parts)
        or any(":" in part or "\x00" in part for part in parts)
        or any(part != part.rstrip(" .") for part in parts)
        or any(
            part.split(".", 1)[0].upper() in WINDOWS_RESERVED_NAMES for part in parts
        )
    ):
        raise RuntimeError(f"压缩包包含不安全路径：{name!r}")
    return tuple(parts), is_dir


def safe_extract_zip(archive: Path, destination: Path) -> None:
    destination = destination.resolve()
    with zipfile.ZipFile(archive) as bundle:
        plan: list[tuple[zipfile.ZipInfo, Path, bool]] = []
        seen: set[str] = set()
        for info in bundle.infolist():
            if info.flag_bits & 0x1:
                raise RuntimeError(f"拒绝解压加密条目：{info.filename!r}")
            if stat.S_ISLNK(info.external_attr >> 16):
                raise RuntimeError(f"拒绝解压符号链接：{info.filename!r}")
            parts, is_dir = safe_zip_parts(info.filename)
            target = destination.joinpath(*parts)
            if not target.resolve().is_relative_to(destination):
                raise RuntimeError(f"压缩包路径越出目标目录：{info.filename!r}")
            key = str(target).casefold()
            if key in seen:
                raise RuntimeError(f"压缩包包含重复路径：{info.filename!r}")
            seen.add(key)
            plan.append((info, target, is_dir))

        for info, target, is_dir in plan:
            if is_dir:
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info) as source, target.open("xb") as output:
                shutil.copyfileobj(source, output, CHUNK_SIZE)


def get_reusable_cli() -> Path | None:
    if not EXTRACT_DIR.exists():
        return None
    marker = EXTRACT_DIR / MARKER_NAME
    if EXTRACT_DIR.is_dir() and marker.is_file():
        try:
            if marker.read_text(encoding="utf-8").strip() == EXPECTED_SHA256:
                return locate_cli(EXTRACT_DIR)
        except (OSError, UnicodeError, RuntimeError):
            pass
    raise RuntimeError(f"解压目录已存在但未通过校验，拒绝覆盖：{EXTRACT_DIR}")


def extract_archive(archive: Path) -> Path:
    staging = Path(tempfile.mkdtemp(prefix=f".{EXTRACT_DIR.name}.", dir=RUNTIME_DIR))
    moved = False
    try:
        log(f"安全解压到独立目录：{EXTRACT_DIR}")
        safe_extract_zip(archive, staging)
        cli_relative = locate_cli(staging).relative_to(staging.resolve())
        with (staging / MARKER_NAME).open(
            "x", encoding="utf-8", newline="\n"
        ) as stream:
            stream.write(EXPECTED_SHA256 + "\n")
        if EXTRACT_DIR.exists():
            raise RuntimeError(f"解压目标已存在，拒绝覆盖：{EXTRACT_DIR}")
        try:
            staging.rename(EXTRACT_DIR)
        except FileExistsError as exc:
            raise RuntimeError(f"解压目标已存在，拒绝覆盖：{EXTRACT_DIR}") from exc
        moved = True
        return (EXTRACT_DIR / cli_relative).resolve()
    finally:
        if not moved and staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def prepare() -> Path:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    archive = get_verified_archive()
    cli = get_reusable_cli()
    if cli is not None:
        log(f"复用已解压目录：{EXTRACT_DIR}")
        return cli
    return extract_archive(archive)


def main() -> int:
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(errors="backslashreplace")
    try:
        cli_path = prepare()
    except Exception as exc:
        print(f"准备失败：{exc}", file=sys.stderr)
        return 1
    print(cli_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
