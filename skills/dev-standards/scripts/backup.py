#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""改前快照与回滚。

快照目录：<root>/.dev-standards/backup/<时间戳>/

用法：
    python backup.py save <文件...>              生成快照
    python backup.py list                        列出所有快照
    python backup.py show <快照名>               查看快照内容
    python backup.py restore <文件> [--yes]      把单个文件恢复到最近快照
    python backup.py restore --all [--yes]       恢复最近快照的全部文件
    python backup.py restore <文件> --snapshot 20261021-101500 [--yes]

默认不给 --yes 时只打印将要覆盖的文件，不实际写入。
"""

import argparse
import hashlib
import json
import re
import sys
import uuid

from path_safety import (atomic_write, checked_path, ensure_directory,
                         exclusive_write, project_root, relative_path)
from datetime import datetime
from pathlib import Path

STORE_DIR = ".dev-standards"
BACKUP_DIR = "backup"
FILES_DIR = "files"


def out(msg=""):
    print(msg)


def store_root(root):
    return checked_path(root, Path(root) / STORE_DIR / BACKUP_DIR, kind="dir")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def project_relative(path, root, must_exist=True):
    """返回项目内相对路径；项目外、链接逃逸和根目录本身返回 None。"""
    try:
        candidate = checked_path(root, path, write=True)
        if must_exist and not candidate.is_file():
            return None
        return relative_path(candidate.relative_to(root).as_posix())
    except (OSError, ValueError):
        return None


def manifest_relative(raw):
    """只接受普通相对路径，拒绝绝对路径、盘符和 .. 穿越。"""
    try:
        return relative_path(raw)
    except ValueError:
        return None


def cmd_save(args):
    root = project_root(args.root)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "-" + uuid.uuid4().hex
    snap = checked_path(root, store_root(root) / ts, kind="dir", write=True)
    sources = []
    seen = set()
    for raw in args.files:
        p = Path(raw)
        rel = project_relative(p, root)
        if rel is None:
            out("拒绝（文件不在项目根内或不是普通文件）：%s" % raw)
            return 2
        if rel.as_posix() not in seen:
            sources.append((checked_path(root, p), rel))
            seen.add(rel.as_posix())
    if not sources:
        out("没有任何文件被快照。")
        return 2
    ensure_directory(root, snap.parent)
    snap.mkdir(exist_ok=False)
    entries = []
    for p, rel in sources:
        checked_path(root, p)
        data = p.read_bytes()
        dest = snap / FILES_DIR / rel
        exclusive_write(root, dest, data)
        checked_path(root, dest)
        saved = dest.read_bytes()
        digest = hashlib.sha256(saved).hexdigest()
        if len(saved) != len(data) or digest != hashlib.sha256(data).hexdigest():
            raise ValueError("快照落盘后大小或 SHA256 校验失败：%s" % rel)
        entries.append({"rel": rel.as_posix(), "bytes": len(saved), "sha256": digest})
        out("已快照 %s" % rel)
    manifest = {
        "created": datetime.now().isoformat(timespec="seconds"),
        "root": str(root),
        "tag": args.tag or "",
        "files": entries,
    }
    exclusive_write(root, snap / "manifest.json",
                    json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
    out("")
    out("快照完成：%s（%d 个文件）" % (snap, len(entries)))
    out("回滚：python backup.py restore --all --snapshot %s --yes" % ts)
    return 0


def _snapshots(root):
    d = store_root(root)
    if not d.is_dir():
        return []
    items = []
    for p in sorted(d.iterdir()):
        checked_path(root, p, kind="dir")
        mf = checked_path(root, p / "manifest.json")
        if mf.is_file():
            manifest = json.loads(mf.read_text(encoding="utf-8"))
            if (not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list)
                    or not all(isinstance(entry, dict) for entry in manifest["files"])):
                raise ValueError("快照清单结构非法：%s" % mf)
            items.append((p.name, manifest))
    return items


def cmd_list(args):
    root = project_root(args.root)
    items = _snapshots(root)
    if not items:
        out("没有快照。位置：%s" % store_root(root))
        return 0
    for name, mf in items:
        tag = (" [%s]" % mf["tag"]) if mf.get("tag") else ""
        out("%s%s  %d 个文件  %s" % (name, tag, len(mf["files"]), mf.get("created", "")))
        for f in mf["files"]:
            out("    %s (%d bytes)" % (f["rel"], f["bytes"]))
    return 0


def _pick_snapshot(root, snapshot):
    items = _snapshots(root)
    if not items:
        out("没有可用快照。")
        return None
    if snapshot:
        for name, mf in items:
            if name == snapshot:
                return name, mf
        out("找不到快照 %s" % snapshot)
        return None
    return items[-1]


def _restore_entries(root, snap_name, manifest, entries, yes):
    name = relative_path(snap_name)
    if len(name.parts) != 1:
        raise ValueError("快照名称非法")
    base = checked_path(root, store_root(root) / name / FILES_DIR, kind="dir")
    plan = []
    seen = set()
    for e in entries:
        if not isinstance(e, dict):
            raise ValueError("快照文件条目必须是对象")
        rel = manifest_relative(e.get("rel"))
        if rel is None or rel.as_posix().casefold() in seen:
            raise ValueError("快照清单路径非法或重复：%r" % e.get("rel"))
        seen.add(rel.as_posix().casefold())
        src = checked_path(root, base / rel)
        dst = checked_path(root, root / rel, write=True)
        data = src.read_bytes()
        size, digest = e.get("bytes"), e.get("sha256")
        if (type(size) is not int or size < 0 or not isinstance(digest, str)
                or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or len(data) != size or hashlib.sha256(data).hexdigest() != digest):
            raise ValueError("快照大小或 SHA256 校验失败：%s" % rel)
        plan.append((src, dst, data))
    if not plan:
        out("没有可恢复的文件。")
        return 2

    out("将从快照 %s 恢复 %d 个文件：" % (snap_name, len(plan)))
    for src, dst, e in plan:
        state = "覆盖" if dst.exists() else "新建"
        out("  [%s] %s" % (state, dst))
    if not yes:
        out("")
        out("这是预演。确认无误后加 --yes 实际执行。")
        return 0

    for src, dst, data in plan:
        checked_path(root, src)
        checked_path(root, dst, write=True)
    for src, dst, data in plan:
        atomic_write(root, dst, data)
        out("已恢复 %s" % dst)
    out("")
    out("完成。建议重跑一次检查：python check.py <路径>")
    return 0


def cmd_restore(args):
    root = project_root(args.root)
    got = _pick_snapshot(root, args.snapshot)
    if not got:
        return 2
    snap_name, manifest = got
    if args.all:
        return _restore_entries(root, snap_name, manifest, manifest["files"], args.yes)

    if not args.files:
        out("需要指定文件，或用 --all 恢复整个快照。")
        return 2
    want = set()
    for raw in args.files:
        rel = project_relative(Path(raw), root, must_exist=False)
        if rel is None:
            out("拒绝恢复项目根外文件：%s" % raw)
            return 2
        want.add(rel.as_posix())
    entries = [e for e in manifest["files"] if e.get("rel") in want]
    missing = want - {e.get("rel") for e in entries}
    if missing:
        out("快照缺少请求文件，拒绝部分恢复：%s" % ", ".join(sorted(missing)))
        return 2
    return _restore_entries(root, snap_name, manifest, entries, args.yes)


def cmd_show(args):
    root = project_root(args.root)
    got = _pick_snapshot(root, args.snapshot)
    if not got:
        return 2
    name, mf = got
    out("快照 %s  创建于 %s" % (name, mf.get("created", "")))
    for f in mf["files"]:
        out("  %s  %d bytes  sha256=%s" % (f["rel"], f["bytes"], f["sha256"][:12]))
    return 0


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="dev-standards 快照与回滚")
    ap.add_argument("--root", default=".", help="项目根目录，默认当前目录")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("save", help="生成快照")
    s.add_argument("files", nargs="+")
    s.add_argument("--tag", default="", help="给快照起个名字，便于识别")
    s.set_defaults(func=cmd_save)

    s = sub.add_parser("list", help="列出快照")
    s.set_defaults(func=cmd_list)

    s = sub.add_parser("show", help="查看快照内容")
    s.add_argument("--snapshot", default=None)
    s.set_defaults(func=cmd_show)

    s = sub.add_parser("restore", help="回滚")
    s.add_argument("files", nargs="*")
    s.add_argument("--all", action="store_true", help="恢复整个快照")
    s.add_argument("--snapshot", default=None, help="指定快照名，默认最近一个")
    s.add_argument("--yes", action="store_true", help="实际写入；不加则只预演")
    s.set_defaults(func=cmd_restore)

    args = ap.parse_args()
    try:
        return args.func(args)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        out("操作失败：%s" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
