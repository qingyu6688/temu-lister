"""用 Windows DPAPI 加密密钥，只有当前 Windows 用户能解开。"""

import base64
import ctypes
from ctypes import wintypes

from .errors import UserError

_UI_FORBIDDEN = 0x1


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


_crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.LocalFree.argtypes = [ctypes.c_void_p]


def _call(function: ctypes._CFuncPtr, content: bytes) -> bytes:
    buffer = ctypes.create_string_buffer(content, len(content))
    source = _Blob(len(content), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    target = _Blob()
    if not function(
        ctypes.byref(source), None, None, None, None, _UI_FORBIDDEN, ctypes.byref(target)
    ):
        raise UserError("密钥加解密失败。更换过电脑或 Windows 用户时，请重新填写密钥")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        _kernel32.LocalFree(ctypes.cast(target.data, ctypes.c_void_p))


def encrypt(text: str) -> str:
    return base64.b64encode(_call(_crypt32.CryptProtectData, text.encode("utf-8"))).decode("ascii")


def decrypt(text: str) -> str:
    return _call(_crypt32.CryptUnprotectData, base64.b64decode(text)).decode("utf-8")
