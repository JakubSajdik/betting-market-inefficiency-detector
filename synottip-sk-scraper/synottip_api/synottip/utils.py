from __future__ import annotations

import base64
import struct
from datetime import datetime, timezone
from typing import Any, Optional


def bytes_to_str(v: Any) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, bytes):
        # Most strings look like UTF-8, but some appear in a Central European
        # single-byte encoding; try a small fallback to reduce "�" mojibake.
        try:
            s = v.decode("utf-8")
        except UnicodeDecodeError:
            s = v.decode("cp1250", errors="replace")
        else:
            if "\ufffd" in s:
                s2 = v.decode("cp1250", errors="replace")
                if s2.count("\ufffd") < s.count("\ufffd"):
                    s = s2
        return s.strip()
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, int):
        return str(v)
    return None


def fixed32_to_float(v: Any) -> Optional[float]:
    if not isinstance(v, int):
        return None
    u = v & 0xFFFFFFFF
    return struct.unpack("<f", struct.pack("<I", u))[0]


def b64_to_bytes(s: str) -> bytes:
    return base64.b64decode(s)


def ms_to_utc_iso(ms: int) -> str:
    return (
        datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def local_tz_offset_str() -> str:
    # "+0100" / "+0200" based on local machine timezone.
    return datetime.now().astimezone().strftime("%z") or "+0000"


def wcf_date_str(dt: datetime, offset: Optional[str] = None) -> str:
    off = offset or local_tz_offset_str()
    # JS uses local milliseconds with current offset string.
    ms = int(dt.timestamp() * 1000)
    return f"/Date({ms}{off})/"

