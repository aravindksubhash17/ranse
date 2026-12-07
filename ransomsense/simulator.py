"""Benign, Windows-only disposable-file activity. Never accepts an existing sandbox.

Directory handles pin every ancestor against relocation. Newly created files are
written, renamed and marked for deletion through the SAME exclusive handle, so a
path substitution cannot redirect a later operation to a pre-existing file.
"""

import ctypes
import os
import re
import threading
import uuid
from ctypes import wintypes
from pathlib import Path

from .folders import absolute, blocked_entry, validate_folder


class SandboxError(ValueError):
    pass


def _kernel():
    if os.name != "nt":
        raise SandboxError("The safe activity simulator requires Windows.")
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                               wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    api.CreateFileW.restype = wintypes.HANDLE
    api.CloseHandle.argtypes = (wintypes.HANDLE,)
    api.CloseHandle.restype = wintypes.BOOL
    api.SetFileInformationByHandle.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    api.SetFileInformationByHandle.restype = wintypes.BOOL
    return api


def _open_handle(api, path, access, share, creation, flags):
    handle = api.CreateFileW(str(path), access, share, None, creation, flags, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


class PinnedDirectory:
    """Hold directory handles without FILE_SHARE_DELETE until all operations finish."""

    def __init__(self, path):
        self.path = absolute(path)
        self.handles = []
        self.api = _kernel()

    def __enter__(self):
        try:
            # Top down: an ancestor cannot move between checking and opening a child.
            for part in reversed((self.path, *self.path.parents)):
                # FILE_LIST_DIRECTORY is needed: metadata-only access does not enforce sharing.
                # Read sharing only also prevents writable reparse-point handles.
                handle = _open_handle(self.api, part, 0x81, 0x1, 3, 0x02000000 | 0x00200000)
                self.handles.append(handle)
                if part != Path(part.anchor) and blocked_entry(part):
                    raise SandboxError("Sandbox ancestors must not be hidden/system folders or reparse points.")
            validate_folder(self.path)
            return self
        except Exception:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        for handle in reversed(self.handles):
            self.api.CloseHandle(handle)
        self.handles.clear()


class _RenameInfo(ctypes.Structure):
    _fields_ = [("ReplaceIfExists", wintypes.BOOL), ("RootDirectory", wintypes.HANDLE),
                ("FileNameLength", wintypes.DWORD), ("FileName", wintypes.WCHAR * 1)]


class _UnicodeString(ctypes.Structure):
    _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT),
                ("Buffer", wintypes.LPWSTR)]


class _ObjectAttributes(ctypes.Structure):
    _fields_ = [("Length", wintypes.ULONG), ("RootDirectory", wintypes.HANDLE),
                ("ObjectName", ctypes.POINTER(_UnicodeString)), ("Attributes", wintypes.ULONG),
                ("SecurityDescriptor", ctypes.c_void_p), ("SecurityQualityOfService", ctypes.c_void_p)]


class _IoStatus(ctypes.Structure):
    _fields_ = [("Status", ctypes.c_void_p), ("Information", ctypes.c_size_t)]


def _create_child_handle(parent_handle, name, directory=False):
    """Atomically create a new child AND hold its handle; mkdir+open has a race.

    NtCreateFile is needed because Win32 CreateDirectory does not return a handle.
    The validated name is a single generated leaf relative to the pinned parent.
    FILE_CREATE refuses existing objects. Read-only sharing pins the new directory
    while its identity is captured, before returning a Sandbox to the UI.
    """
    if not name or name in (".", "..") or any(c in name for c in "/\\:"):
        raise SandboxError("A sandbox child name must be a single relative filename.")
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtCreateFile.argtypes = (ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD,
                                 ctypes.POINTER(_ObjectAttributes), ctypes.POINTER(_IoStatus),
                                 ctypes.c_void_p, wintypes.ULONG, wintypes.ULONG, wintypes.ULONG,
                                 wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG)
    ntdll.NtCreateFile.restype = wintypes.LONG
    ntdll.RtlNtStatusToDosError.argtypes = (wintypes.LONG,)
    ntdll.RtlNtStatusToDosError.restype = wintypes.ULONG
    buffer = ctypes.create_unicode_buffer(name)
    length = len(name.encode("utf-16-le"))
    string = _UnicodeString(length, length + 2, ctypes.cast(buffer, wintypes.LPWSTR))
    attributes = _ObjectAttributes(ctypes.sizeof(_ObjectAttributes), parent_handle,
                                   ctypes.pointer(string), 0x40 | 0x1000, None, None)
    handle, status = wintypes.HANDLE(), _IoStatus()
    # LIST_DIRECTORY | READ_ATTRIBUTES | SYNCHRONIZE; share READ; FILE_CREATE;
    # DIRECTORY_FILE | SYNCHRONOUS_IO_NONALERT | OPEN_REPARSE_POINT.
    access = 0x100081 if directory else 0x40000000 | 0x10000 | 0x100000
    options = 0x200021 if directory else 0x200060
    result = ntdll.NtCreateFile(ctypes.byref(handle), access, ctypes.byref(attributes),
                              ctypes.byref(status), None, 0, 1 if directory else 0, 2, options, None, 0)
    if result < 0:
        error = ntdll.RtlNtStatusToDosError(result)
        if error in (80, 183):
            raise FileExistsError("That disposable name already exists; create a new test folder.")
        raise ctypes.WinError(error)
    return handle.value


def _rename_handle(handle, destination):
    # A simple name + NULL RootDirectory means rename IN THE SOURCE DIRECTORY
    # in native FILE_RENAME_INFORMATION (unlike a Win32 relative pathname).
    # There is no destination-directory lookup or reopening of our pinned folder.
    if not destination or destination in (".", "..") or any(c in destination for c in "/\\:"):
        raise SandboxError("A rename destination must stay directly inside the sandbox.")
    encoded = destination.encode("utf-16-le")
    size = max(ctypes.sizeof(_RenameInfo), _RenameInfo.FileName.offset + len(encoded) + 2)
    buffer = ctypes.create_string_buffer(size)
    info = _RenameInfo.from_buffer(buffer)
    info.ReplaceIfExists = False
    info.RootDirectory = None
    info.FileNameLength = len(encoded)
    ctypes.memmove(ctypes.addressof(buffer) + _RenameInfo.FileName.offset, encoded, len(encoded))
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtSetInformationFile.argtypes = (wintypes.HANDLE, ctypes.POINTER(_IoStatus), ctypes.c_void_p,
                                         wintypes.ULONG, ctypes.c_int)
    ntdll.NtSetInformationFile.restype = wintypes.LONG
    ntdll.RtlNtStatusToDosError.argtypes = (wintypes.LONG,)
    ntdll.RtlNtStatusToDosError.restype = wintypes.ULONG
    status = _IoStatus()
    result = ntdll.NtSetInformationFile(handle, ctypes.byref(status), buffer, size, 10)
    if result < 0:
        raise ctypes.WinError(ntdll.RtlNtStatusToDosError(result))


class Sandbox:
    def __init__(self, path, identity):
        self._path, self._identity = path, identity
        self._running = threading.Lock()

    @property
    def path(self):
        return self._path

    @staticmethod
    def new_name():
        return "RansomSense-Test-" + uuid.uuid4().hex[:12]

    @classmethod
    def create(cls, parent, name):
        if not isinstance(name, str) or not re.fullmatch(r"RansomSense-Test-[0-9a-f]{12}", name):
            raise SandboxError("Choose a new RansomSense-Test folder name; paths and existing folders are not accepted.")
        parent = validate_folder(parent)
        with PinnedDirectory(parent) as pinned:
            path = parent / name
            handle = _create_child_handle(pinned.handles[-1], name, directory=True)
            try:
                info = path.stat()
                return cls(path, (info.st_dev, info.st_ino))
            finally:
                pinned.api.CloseHandle(handle)

    def run(self, mode, cancel=None):
        if mode not in ("benign", "burst"):
            raise ValueError("Choose benign or burst activity.")
        if not self._running.acquire(blocking=False):
            raise SandboxError("A simulator run is already active.")
        cancel = cancel or threading.Event()
        result = dict(created=0, modified=0, renamed=0, deleted=0)
        try:
            with PinnedDirectory(self.path) as pinned:
                info = self.path.stat()
                if (info.st_dev, info.st_ino) != self._identity:
                    raise SandboxError("The test folder was replaced; create a new sandbox.")
                for _ in range(2 if mode == "benign" else 48):
                    if cancel.is_set():
                        break
                    if blocked_entry(self.path):
                        raise SandboxError("The test folder's attributes changed; create a new sandbox.")
                    stem = "demo-" + uuid.uuid4().hex
                    suffix = ".md" if mode == "benign" else ".rsdemo"
                    self._exercise_file(pinned.api, pinned.handles[-1], stem, suffix, result)
                    if cancel.wait(0.3 if mode == "benign" else 0.015):
                        break
            result["cancelled"] = cancel.is_set()
            return result
        finally:
            self._running.release()

    @staticmethod
    def _exercise_file(api, directory_handle, stem, suffix, result):
        import msvcrt

        # CREATE_NEW, no sharing, GENERIC_WRITE | DELETE: refuses any existing name.
        handle = _create_child_handle(directory_handle, stem + ".txt")
        try:
            fd = msvcrt.open_osfhandle(handle, os.O_WRONLY | os.O_BINARY)
        except Exception:
            api.CloseHandle(handle)
            raise
        with os.fdopen(fd, "wb") as stream:  # Owns and closes this handle, even on errors.
            stream.write(b"RansomSense disposable demonstration file.\n")
            stream.flush()
            result["created"] += 1
            stream.write(b"Benign appended demonstration text; no encryption.\n")
            stream.flush()
            result["modified"] += 1
            _rename_handle(handle, stem + suffix)
            result["renamed"] += 1
            delete = wintypes.BOOL(True)
            if not api.SetFileInformationByHandle(handle, 4, ctypes.byref(delete), ctypes.sizeof(delete)):
                raise ctypes.WinError(ctypes.get_last_error())
        result["deleted"] += 1
