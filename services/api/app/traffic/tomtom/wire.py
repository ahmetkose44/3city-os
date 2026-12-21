"""Bağımlılıksız protobuf tel biçimi okuyucu (proto2). Hem Mapbox Vector Tile hem TomTom TrafficFlowGroup için.

Alan türleri: 0 varint, 1 sabit 64 bit, 2 uzunluklu (mesaj, bayt, dizi, paketli), 5 sabit 32 bit.
"""
from __future__ import annotations

import struct
from collections.abc import Iterator


def varint(buf: bytes, i: int) -> tuple[int, int]:
    shift = result = 0
    while True:
        if i >= len(buf):
            raise ValueError("kesik varint")
        b = buf[i]
        i += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, i
        shift += 7
        if shift > 70:
            raise ValueError("bozuk varint")


def fields(buf: bytes) -> Iterator[tuple[int, int, object]]:
    """(alan no, tel türü, değer) üretir. Uzunluklu değer bytes, varint int, sabitler ham bytes döner."""
    i, n = 0, len(buf)
    while i < n:
        key, i = varint(buf, i)
        no, wt = key >> 3, key & 7
        if wt == 0:
            v, i = varint(buf, i)
        elif wt == 1:
            v, i = buf[i:i + 8], i + 8
        elif wt == 2:
            ln, i = varint(buf, i)
            v, i = buf[i:i + ln], i + ln
            if i > n:
                raise ValueError("kesik alan")
        elif wt == 5:
            v, i = buf[i:i + 4], i + 4
        else:
            raise ValueError(f"desteklenmeyen tel türü {wt}")
        yield no, wt, v


def zigzag(n: int) -> int:
    return (n >> 1) ^ -(n & 1)


def signed64(n: int) -> int:
    """int64 alanlar negatifken 10 baytlık ikiye tümleyen varint olarak gelir."""
    return n - (1 << 64) if n >= 1 << 63 else n


def f32(b: bytes) -> float:
    return struct.unpack("<f", b)[0]


def f64(b: bytes) -> float:
    return struct.unpack("<d", b)[0]


def packed_varints(b: bytes) -> list[int]:
    out, i = [], 0
    while i < len(b):
        v, i = varint(b, i)
        out.append(v)
    return out


# ---- testler ve örnek veri üretimi için yazıcı ----
def enc_varint(n: int) -> bytes:
    if n < 0:
        n += 1 << 64
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def enc(no: int, v) -> bytes:
    """Basit kodlayıcı: int → varint, bool → varint, float → sabit 32, bytes → uzunluklu."""
    if isinstance(v, bool):
        return enc_varint(no << 3) + enc_varint(int(v))
    if isinstance(v, int):
        return enc_varint(no << 3) + enc_varint(v)
    if isinstance(v, float):
        return enc_varint(no << 3 | 5) + struct.pack("<f", v)
    if isinstance(v, str):
        v = v.encode()
    return enc_varint(no << 3 | 2) + enc_varint(len(v)) + bytes(v)
