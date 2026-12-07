"""Validate the explicit scope without opening file contents or following links."""

import ctypes
import os
import stat
from pathlib import Path


class SelectionError(ValueError):
    pass


def absolute(path):
    return Path(os.path.abspath(os.fspath(path)))  # Deliberately NOT resolve(): inspect links first.


def validate_local_path(path) -> Path:
    p = absolute(path)
    if str(p).startswith(("\\\\", "//")):
        raise SelectionError("Choose a normal local path, not a network share or device path.")
    if os.name == "nt" and ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor)) not in (2, 3, 6):
        raise SelectionError("Choose a path on a local drive, not a mapped network drive.")
    return p


def validate_log_directory(path) -> Path:
    """Allow hidden local AppData, but never network locations or redirecting links."""
    p = validate_local_path(path)
    for part in (p, *p.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise SelectionError("The log directory must not use symbolic links, junctions or reparse points.")
    return p.resolve()


def blocked_entry(path: Path) -> bool:
    if path.name.startswith("."):
        return True
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False  # A deletion or rename source need not still exist.
    attrs = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attrs & (0x2 | 0x4 | 0x400))


def validate_folder(path) -> Path:
    p = validate_local_path(path)
    if p == Path(p.anchor) or str(p).startswith(("\\\\", "//")):
        raise SelectionError("Choose a local folder, not a drive root or network share.")
    try:
        if os.name == "nt":
            for variable in ("WINDIR", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
                value = os.environ.get(variable)
                if value and p.is_relative_to(absolute(value)):
                    raise SelectionError("System and application installation folders are excluded.")
        for item in (p, *p.parents):
            if item != Path(item.anchor) and blocked_entry(item):
                raise SelectionError("Hidden/system folders, symbolic links and junctions are excluded.")
        if not p.is_dir():
            raise SelectionError("The selected folder does not exist or is not a directory.")
        with os.scandir(p) as entries:
            next(entries, None)  # Check listing permission; do not read file contents.
    except OSError as exc:
        raise SelectionError(f"Cannot access the selected folder: {exc.strerror or exc}") from exc
    return p


class FolderScope:
    def __init__(self, paths):
        if not paths or len(paths) > 32:
            raise SelectionError("Select between 1 and 32 folders.")
        self.roots = tuple(validate_folder(p) for p in paths)
        if len(set(self.roots)) != len(self.roots):
            raise SelectionError("The same folder was selected more than once.")
        self.aliases = {root: f"F{i}" for i, root in enumerate(self.roots, 1)}
        self.identities = {p: (p.stat().st_dev, p.stat().st_ino) for p in self.roots}
        if len(set(self.identities.values())) != len(self.roots):
            raise SelectionError("The same physical folder was selected more than once.")

    def locate(self, path):
        if not path:
            return None
        p = absolute(os.fsdecode(path))
        alias = self.aliases.get(p.parent)
        if alias is None or blocked_entry(p):
            return None
        # Recheck the parent to reject a directory replaced by a junction since selection.
        if blocked_entry(p.parent):
            return None
        return alias, p.name

    def check_health(self):
        for p, identity in self.identities.items():
            validate_folder(p)
            info = p.stat()
            if (info.st_dev, info.st_ino) != identity:
                raise SelectionError("A selected folder was replaced; stop and select it again.")
