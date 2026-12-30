"""Juno OS 1.0 Phase 4 — Direct Linux PAM Authentication (`libpam.so.0` FFI).

Security guardrails (`rules.md`):
- Zero hardcoded or pre-set passwords, PINs, or backdoors.
- Mutable C passphrase buffer (`pw_buf`) is zeroized via `ctypes.memset` immediately after PAM
  verification (`libpam` frees `strdup`-allocated `PamResponse.resp` buffers).
- Honest CPython memory limitation: incoming Python `str` (`passphrase`) and intermediate
  UTF-8 `bytes` (`raw`) are immutable CPython heap objects and cannot be safely zeroized in
  place from pure Python without undefined runtime behavior; references are dropped promptly
  so they can be reclaimed by garbage collection, and passphrases are never logged, printed,
  persisted to disk, or passed via CLI arguments.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import getpass
import os
from pathlib import Path
import sys

PAM_SUCCESS = 0
PAM_PROMPT_ECHO_OFF = 1
PAM_PROMPT_ECHO_ON = 2
PAM_ERROR_MSG = 3
PAM_TEXT_INFO = 4
PAM_CONV_ERR = 19

# Debian 13 ("Trixie") canonical PAM services (login includes common-auth + common-account)
DEBIAN_PAM_SERVICES: tuple[bytes, ...] = (b"login", b"common-auth")


class _PamMessage(ctypes.Structure):
    _fields_ = [
        ("msg_style", ctypes.c_int),
        ("msg", ctypes.c_char_p),
    ]


class _PamResponse(ctypes.Structure):
    _fields_ = [
        ("resp", ctypes.c_void_p),
        ("resp_retcode", ctypes.c_int),
    ]


_CONV_FUNC = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_int,
    ctypes.POINTER(ctypes.POINTER(_PamMessage)),
    ctypes.POINTER(ctypes.POINTER(_PamResponse)),
    ctypes.c_void_p,
)


class _PamConv(ctypes.Structure):
    _fields_ = [
        ("conv", _CONV_FUNC),
        ("appdata_ptr", ctypes.c_void_p),
    ]


def current_username() -> str:
    try:
        name = getpass.getuser()
        if name:
            return name
    except Exception:
        pass
    return os.environ.get("USER", "user")


def _load_libpam_and_libc() -> tuple[ctypes.CDLL, ctypes.CDLL]:
    pam_name = ctypes.util.find_library("pam") or "libpam.so.0"
    c_name = ctypes.util.find_library("c") or "libc.so.6"
    libpam = ctypes.CDLL(pam_name)
    libc = ctypes.CDLL(c_name)
    libc.calloc.argtypes = [ctypes.c_size_t, ctypes.c_size_t]
    libc.calloc.restype = ctypes.c_void_p
    libc.strdup.argtypes = [ctypes.c_char_p]
    libc.strdup.restype = ctypes.c_void_p

    libpam.pam_start.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(_PamConv),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    libpam.pam_start.restype = ctypes.c_int
    libpam.pam_authenticate.argtypes = [ctypes.c_void_p, ctypes.c_int]
    libpam.pam_authenticate.restype = ctypes.c_int
    libpam.pam_acct_mgmt.argtypes = [ctypes.c_void_p, ctypes.c_int]
    libpam.pam_acct_mgmt.restype = ctypes.c_int
    libpam.pam_end.argtypes = [ctypes.c_void_p, ctypes.c_int]
    libpam.pam_end.restype = ctypes.c_int
    return libpam, libc


def _select_pam_services(pam_d_dir: Path = Path("/etc/pam.d")) -> list[bytes]:
    """Return available Debian PAM auth services (`common-auth` / `login` only)."""
    present: list[bytes] = []
    for svc in (b"common-auth", b"login"):
        if (pam_d_dir / svc.decode("ascii")).is_file():
            present.append(svc)
    return present if present else [b"common-auth", b"login"]


def _authenticate_with_libpam(
    libpam: Any,
    libc: Any,
    username: str,
    passphrase: str,
    *,
    pam_d_dir: Path = Path("/etc/pam.d"),
) -> tuple[bool, str]:
    """Execute PAM conversation using `common-auth` / `login` and pass `0` to `pam_end` on success."""
    # Note: `passphrase` (str) and `raw` (bytes) are immutable CPython objects; we zeroize
    # the mutable C buffer `pw_buf` immediately in `finally:` below.
    raw = passphrase.encode("utf-8")
    pw_buf = ctypes.create_string_buffer(raw)
    del raw
    user_bytes = username.encode("utf-8")

    try:
        @_CONV_FUNC
        def _conv(num_msg, msg_ptr, resp_ptr, _appdata):
            if num_msg <= 0:
                return PAM_CONV_ERR
            arr_addr = libc.calloc(num_msg, ctypes.sizeof(_PamResponse))
            if not arr_addr:
                return PAM_CONV_ERR
            arr = ctypes.cast(arr_addr, ctypes.POINTER(_PamResponse))
            for i in range(num_msg):
                style = msg_ptr[i].contents.msg_style
                if style in (PAM_PROMPT_ECHO_OFF, PAM_PROMPT_ECHO_ON):
                    dup = libc.strdup(pw_buf.value)
                    if not dup:
                        return PAM_CONV_ERR
                    arr[i].resp = dup
                    arr[i].resp_retcode = 0
                else:
                    arr[i].resp = None
                    arr[i].resp_retcode = 0
            resp_ptr[0] = arr
            return PAM_SUCCESS

        conv = _PamConv(_conv, None)
        for service in _select_pam_services(pam_d_dir):
            handle = ctypes.c_void_p()
            rc = libpam.pam_start(service, user_bytes, ctypes.byref(conv), ctypes.byref(handle))
            if rc != PAM_SUCCESS or not handle.value:
                continue
            pam_status = PAM_CONV_ERR
            auth_rc = PAM_CONV_ERR
            try:
                auth_rc = libpam.pam_authenticate(handle, 0)
                if auth_rc == PAM_SUCCESS:
                    acct_rc = libpam.pam_acct_mgmt(handle, 0)
                    if acct_rc == PAM_SUCCESS:
                        pam_status = PAM_SUCCESS
                        return True, "Unlocked"
                    pam_status = acct_rc
                else:
                    pam_status = auth_rc
            finally:
                libpam.pam_end(handle, pam_status)
            # Authoritative auth failure: never re-attempt against a second service
            if auth_rc != PAM_SUCCESS:
                break
        return False, "Incorrect passphrase — try again"
    finally:
        # Zeroize temporary mutable C passphrase buffer in memory
        ctypes.memset(ctypes.addressof(pw_buf), 0, ctypes.sizeof(pw_buf))


def verify_pam_passphrase(username: str, passphrase: str) -> tuple[bool, str]:
    """Authenticate `(username, passphrase)` strictly against Linux PAM."""
    if not passphrase:
        return False, "Enter a passphrase to unlock"

    if not sys.platform.startswith("linux"):
        return False, "Linux PAM is only available on Debian/Linux hosts"

    try:
        libpam, libc = _load_libpam_and_libc()
    except OSError:
        return False, "PAM authentication service unavailable"

    return _authenticate_with_libpam(libpam, libc, username, passphrase)
