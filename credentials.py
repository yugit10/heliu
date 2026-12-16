"""Use the current Windows user's DPAPI protection. Never serialize the plain key."""
import ctypes as ct
from ctypes import wintypes
import os


class Blob(ct.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ct.c_void_p)]


def transform(raw, *, encrypt):
    if os.name != "nt":
        raise ValueError("本机加密保存仅支持 Windows")
    crypt = ct.WinDLL("crypt32", use_last_error=True)
    fn = crypt.CryptProtectData if encrypt else crypt.CryptUnprotectData
    buf = ct.create_string_buffer(raw)
    source = Blob(len(raw), ct.addressof(buf))
    dest = Blob()
    if not fn(ct.byref(source), None, None, None, None, 1, ct.byref(dest)):
        raise ValueError("Windows 无法处理本机密钥，请用当前用户重新配置。")
    try:
        return ct.string_at(dest.data, dest.size)
    finally:
        ct.memset(dest.data, 0, dest.size)
        ct.windll.kernel32.LocalFree(ct.c_void_p(dest.data))


def store(path, key):
    if not key:
        path.unlink(missing_ok=True)
        return
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(transform(key.encode("ascii"), encrypt=True))
    tmp.replace(path)


def load(path):
    if path.is_file():
        return transform(path.read_bytes(), encrypt=False).decode("ascii")
    return ""
