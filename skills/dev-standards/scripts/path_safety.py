#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""项目写入边界：拒绝链接、重解析点、目录目标和规则来源写入。"""

import os
import stat
import tempfile
from pathlib import Path, PureWindowsPath

SKILL_DIR = Path(__file__).resolve().parent.parent
REPARSE_ATTRIBUTE = 0x400


def is_link_like(path):
    try:
        info = os.lstat(str(path))
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & REPARSE_ATTRIBUTE)


def _plain_chain(path):
    for current in reversed((path,) + tuple(path.parents)):
        if is_link_like(current):
            raise ValueError("路径包含链接或重解析点：%s" % current)
        if current != path and current.exists() and not current.is_dir():
            raise ValueError("路径祖先不是目录：%s" % current)


def project_root(raw):
    expanded = Path(raw).expanduser()
    if ".." in expanded.parts:
        raise ValueError("项目根不得包含父级穿越段：%s" % raw)
    root = Path(os.path.abspath(str(expanded)))
    _plain_chain(root)
    if not root.is_dir():
        raise ValueError("项目根不存在或不是普通目录：%s" % root)
    return root.resolve(strict=True)


def relative_path(raw):
    if not isinstance(raw, str) or not raw or "\\" in raw:
        raise ValueError("必须使用普通相对路径：%r" % raw)
    parts = raw.split("/")
    windows = PureWindowsPath(raw)
    if windows.drive or windows.root or raw.startswith("/"):
        raise ValueError("拒绝绝对路径或盘符：%s" % raw)
    for part in parts:
        if (part in ("", ".", "..") or part.endswith((" ", "."))
                or any(ord(c) < 32 or c in '<>:"|?*' for c in part)
                or (os.path.isreserved(part) if hasattr(os.path, "isreserved") else PureWindowsPath(part).is_reserved())):
            raise ValueError("不安全的相对路径：%s" % raw)
    return Path(*parts)


def checked_path(root, path, kind="file", write=False):
    root = project_root(root)
    if ".." in Path(path).parts:
        raise ValueError("目标不得包含父级穿越段：%s" % path)
    candidate = Path(os.path.abspath(str(path)))
    try:
        candidate.relative_to(root)
        candidate.resolve(strict=False).relative_to(root)
    except ValueError:
        raise ValueError("路径逃出项目根：%s" % candidate)
    if candidate == root and kind != "dir":
        raise ValueError("不能把项目根作为文件：%s" % candidate)
    _plain_chain(candidate)
    if candidate.exists():
        mode = candidate.stat().st_mode
        valid = stat.S_ISDIR(mode) if kind == "dir" else stat.S_ISREG(mode)
        if not valid:
            raise ValueError("目标不是普通%s：%s" % ("目录" if kind == "dir" else "文件", candidate))
    if write:
        home = Path.home()
        protected = [SKILL_DIR, home / ".workbuddy" / "plugins"]
        protected.extend(home / name / "skills" for name in
                         (".workbuddy", ".claude", ".codex", ".gemini", ".cursor"))
        for source in protected:
            try:
                candidate.relative_to(source.resolve(strict=False))
            except ValueError:
                continue
            raise ValueError("规则来源目录只读，拒绝写入：%s" % candidate)
    return candidate


def ensure_directory(root, path):
    path = checked_path(root, path, kind="dir", write=True)
    path.mkdir(parents=True, exist_ok=True)
    return checked_path(root, path, kind="dir", write=True)


def atomic_write(root, path, data):
    """同目录独占临时文件，写完后重新检查目标再原子替换。"""
    path = checked_path(root, path, write=True)
    ensure_directory(root, path.parent)
    descriptor, name = tempfile.mkstemp(prefix=".%s-" % path.name, suffix=".tmp", dir=str(path.parent))
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
        checked_path(root, temporary, write=True)
        checked_path(root, path, write=True)
        os.replace(str(temporary), str(path))
    finally:
        if temporary.exists() and not is_link_like(temporary):
            temporary.unlink()


def exclusive_write(root, path, data):
    path = checked_path(root, path, write=True)
    ensure_directory(root, path.parent)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(str(path), flags, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(data)
    return path
