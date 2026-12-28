# SPDX-FileCopyrightText: 2026 XiaoLaoHus
# SPDX-License-Identifier: MIT

"""In-memory adapter for MitCad 0.97's record-container scanner.

Rewritten streams are internal scanner input only, not saveable SolidWorks
containers. The caller owns temporary storage and geometry verification.
"""

import struct
import zlib

MAGIC = b"\x14\x00\x06\x00\x08\x00"
MAX_STREAM = 64 * 1024 * 1024
MAX_TOTAL = 512 * 1024 * 1024

_TARGET_PREFIX = b"Contents/Config-"
_TARGET_SUFFIX = b"-ResolvedFeatures"
_OLD_CLASS = b"moNativeConfigurationTableFeature_c"
_NEW_CLASS = b"moNativeConfigurationTableXFolder_c"

assert len(_OLD_CLASS) == len(_NEW_CLASS) == 35

_DECL_HEAD = b"\xff\xff\x01\x00" + len(_OLD_CLASS).to_bytes(2, "little")
_DECL_NEEDLE = _DECL_HEAD + _OLD_CLASS
_STRING_MARK = b"\xff\xfe\xff"


def _swap_nibbles(data: bytes) -> bytes:
    return bytes(((b & 0x0F) << 4) | (b >> 4) for b in data)


def _is_target_name(name: bytes) -> bool:
    if len(name) <= len(_TARGET_PREFIX) + len(_TARGET_SUFFIX):
        return False
    if not name.startswith(_TARGET_PREFIX) or not name.endswith(_TARGET_SUFFIX):
        return False
    mid = name[len(_TARGET_PREFIX) : len(name) - len(_TARGET_SUFFIX)]
    return all(48 <= b <= 57 for b in mid)


def _inflate_raw(body: bytes, limit: int) -> bytes | None:
    d = zlib.decompressobj(-zlib.MAX_WBITS)
    out = bytearray()
    chunk = body
    try:
        while chunk:
            piece = d.decompress(chunk, limit - len(out) + 1)
            out += piece
            if len(out) > limit:
                return None
            chunk = d.unconsumed_tail
        out += d.flush(limit - len(out) + 1)
    except zlib.error:
        return None
    if len(out) != limit or not d.eof:
        return None
    return bytes(out)


def _deflate_raw(data: bytes) -> bytes:
    c = zlib.compressobj(6, zlib.DEFLATED, -zlib.MAX_WBITS)
    return c.compress(data) + c.flush()


def _adapt_stream(raw: bytes) -> tuple[bytes, int]:
    buf = bytearray(raw)
    count = 0
    start = 0
    n = len(raw)
    while True:
        at = raw.find(_DECL_NEEDLE, start)
        if at < 0:
            break
        p = at + len(_DECL_NEEDLE)
        if p + 6 > n:
            break
        if raw[p + 2 : p + 5] != _STRING_MARK:
            start = at + 1
            continue
        n_units = raw[p + 5]
        end_str = p + 6 + 2 * n_units
        if n_units == 0 or end_str > n:
            start = at + 1
            continue
        try:
            raw[p + 6 : end_str].decode("utf-16-le", "strict")
        except UnicodeDecodeError:
            start = at + 1
            continue
        buf[at + 6 : p] = _NEW_CLASS
        count += 1
        start = end_str
    return (bytes(buf), count) if count else (raw, 0)


def normalize(data: bytes) -> tuple[bytes, int]:
    out = bytearray()
    copied = 0
    pos = 0
    total = 0
    budget = MAX_TOTAL
    size_data = len(data)

    while True:
        found = data.find(MAGIC, pos)
        if found < 0:
            break
        header = found + len(MAGIC)
        if header + 20 > size_data:
            break
        _, crc, packed, size, name_len = struct.unpack_from("<5I", data, header)
        name_at = header + 20
        body_at = name_at + name_len
        end = body_at + packed
        if (
            name_len == 0
            or name_len > 1024
            or size > MAX_STREAM
            or size > budget
            or end > size_data
        ):
            pos = found + 1
            continue

        budget -= size
        raw = b"" if packed == 0 else _inflate_raw(data[body_at:end], size)
        if raw is None or len(raw) != size or (zlib.crc32(raw) & 0xFFFFFFFF) != crc:
            pos = found + 1
            continue

        pos = end
        name = _swap_nibbles(data[name_at:body_at])
        if not _is_target_name(name):
            continue
        new_raw, hits = _adapt_stream(raw)
        if hits == 0:
            continue

        new_packed = _deflate_raw(new_raw)
        out += data[copied:found]
        out += data[found : header + 4]
        out += struct.pack(
            "<4I",
            zlib.crc32(new_raw) & 0xFFFFFFFF,
            len(new_packed),
            len(new_raw),
            name_len,
        )
        out += data[name_at:body_at]
        out += new_packed
        copied = end
        total += hits

    if total == 0:
        return data, 0
    out += data[copied:]
    return bytes(out), total
