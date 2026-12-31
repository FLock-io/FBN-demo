"""Small operating-system differences: file locks, file changes, waiting for input, text streams.

Windows has no ``fcntl`` and no time zone database, and its ``select`` accepts only sockets.
"""
import os
import sys
import time

try:
    import fcntl
except ImportError:
    fcntl = None
    import msvcrt


def try_lock(descriptor):
    """Take an exclusive lock on an open file, or return False when another process holds it.

    Closing the file releases the lock on every system.
    """
    try:
        if fcntl is not None:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            # Windows locks a byte range from the current position; every caller uses the first byte.
            os.lseek(descriptor, 0, os.SEEK_SET)
            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
    except (BlockingIOError, PermissionError):
        return False
    return True


def file_signature(status):
    """Values that stay equal while a file is unchanged, for an open file or for its path.

    On Windows, Python 3.12 and later report the creation time as st_ctime for a
    path, but the last change for an open file, so it can't be compared there.
    """
    fields = (status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns)
    return fields if os.name == "nt" else fields + (status.st_ctime_ns,)


def wait_readable(descriptor, seconds):
    """Wait up to ``seconds`` until reading would not block; end of input also counts."""
    if os.name != "nt":
        import select
        return bool(select.select([descriptor], [], [], seconds)[0])
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.PeekNamedPipe.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPDWORD,
                                       wintypes.LPDWORD, wintypes.LPDWORD)
    available = wintypes.DWORD()
    peeked = kernel32.PeekNamedPipe(msvcrt.get_osfhandle(descriptor), None, 0, None, ctypes.byref(available), None)
    if not peeked or available.value:
        # A closed pipe, a file and a console cannot be peeked; read them directly.
        return True
    time.sleep(seconds)
    return False


def restrict_to_owner(descriptor):
    """Make a new file owner-only. Windows keeps the folder's own access rules."""
    if hasattr(os, "fchmod"):
        os.fchmod(descriptor, 0o600)


def use_utf8_streams():
    """Windows consoles and pipes default to a legacy encoding that rejects most languages."""
    for stream in (sys.stdin, sys.stdout):
        if hasattr(stream, "reconfigure") and (stream.encoding or "").lower() not in {"utf-8", "utf8"}:
            stream.reconfigure(encoding="utf-8")
