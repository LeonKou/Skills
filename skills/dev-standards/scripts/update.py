#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check or update this installed skill from the official repository; stdlib only."""
import argparse
import io
import json
import re
import stat
import sys
import tempfile
import uuid
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile

sys.dont_write_bytecode = True
from path_safety import is_link_like, project_root, relative_path

REPO = "LeonKou/Skills"
SKILL_PATH = "skills/dev-standards"
LIMIT = 16 * 1024 * 1024
VERSION = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\Z")
SHA = re.compile(r"[0-9a-f]{40}\Z")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url, limit):
    request = Request(url, headers={"User-Agent": "dev-standards-updater"})
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("远端响应超过允许大小")
    return data


def version_of(data):
    lines = data.decode("utf-8-sig").splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("SKILL.md 缺少顶部 frontmatter")
    fields = lines[1:lines.index("---", 1)]
    names = [line.split(":", 1)[1].strip() for line in fields if line.startswith("name:")]
    versions = [line.split(":", 1)[1].strip() for line in fields if line.startswith("version:")]
    if names != ["dev-standards"] or len(versions) != 1 or not VERSION.fullmatch(versions[0]):
        raise ValueError("SKILL.md 需声明 name: dev-standards 和唯一的 version: X.Y.Z")
    return versions[0]


def remote_version():
    # A cached branch head can otherwise look like a legitimate older release.
    url = "https://api.github.com/repos/%s/commits/main?check=%s" % (REPO, uuid.uuid4().hex)
    metadata = json.loads(fetch(url, 1024 * 1024))
    commit = metadata.get("sha") if isinstance(metadata, dict) else None
    if not isinstance(commit, str) or not SHA.fullmatch(commit):
        raise ValueError("无法识别远端提交")
    raw_url = "https://raw.githubusercontent.com/%s/%s/%s/SKILL.md" % (REPO, commit, SKILL_PATH)
    return commit, version_of(fetch(raw_url, 64 * 1024))


def unpack(data, commit, stage):
    prefix = "Skills-%s/%s/" % (commit, SKILL_PATH)
    entries = {}
    total = 0
    with ZipFile(io.BytesIO(data)) as archive:
        for item in archive.infolist():
            if not item.filename.startswith(prefix) or item.filename == prefix:
                continue
            rel = relative_path(item.filename[len(prefix):].rstrip("/"))
            mode = stat.S_IFMT(item.external_attr >> 16)
            expected = stat.S_IFDIR if item.is_dir() else stat.S_IFREG
            if mode not in (0, expected) or any(p.startswith(".") for p in rel.parts):
                raise ValueError("远端包包含不允许的条目：%s" % rel)
            for part in (rel,) + tuple(rel.parents)[:-1]:
                key = part.as_posix().casefold()
                if key in entries and entries[key] != part.as_posix():
                    raise ValueError("远端包路径大小写冲突：%s" % part)
                entries[key] = part.as_posix()
            total += item.file_size
            if total > LIMIT or len(entries) > 1024:
                raise ValueError("远端技能包过大")
            target = stage / rel
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as stream:
                    stream.write(archive.read(item))


def installed_version(root):
    entry = root / "SKILL.md"
    if is_link_like(entry) or not entry.is_file():
        raise ValueError("本地 SKILL.md 不是普通文件")
    with entry.open("rb") as stream:
        data = stream.read(64 * 1024 + 1)
    if len(data) > 64 * 1024:
        raise ValueError("本地 SKILL.md 超过允许大小")
    return version_of(data)


def guard_install(root):
    if root.name != "dev-standards" or any(p.name == "plugins" for p in root.parents):
        raise ValueError("仅允许更新手动安装的 dev-standards 目录")
    if any((root / name).exists() or is_link_like(root / name) for name in
           (".git", "_skillhub_meta.json", "_knot_meta.json")):
        raise ValueError("Git 或市场托管的技能请通过其原有渠道更新")
    if any((p / ".git").exists() or is_link_like(p / ".git") for p in root.parents):
        raise ValueError("Git 工作树中的技能禁止自更新，请用项目原有渠道更新")
    try:
        Path.cwd().resolve().relative_to(root)
    except ValueError:
        return
    raise ValueError("请从技能目录之外执行更新")


def refresh(root, check_only=False):
    root = project_root(root)
    local = installed_version(root)
    commit, remote = remote_version()
    result = {"local": local, "remote": remote, "commit": commit, "status": "current"}
    if local == remote:
        return result
    result["status"] = "different"
    if check_only:
        return result
    guard_install(root)
    lock = root.parent / ".dev-standards-update.lock"
    lock.mkdir()
    try:
        with tempfile.TemporaryDirectory(prefix=".dev-standards-stage-", dir=str(root.parent)) as work:
            stage = Path(work) / root.name
            stage.mkdir()
            url = "https://codeload.github.com/%s/zip/%s" % (REPO, commit)
            unpack(fetch(url, LIMIT), commit, stage)
            if installed_version(stage) != remote:
                raise ValueError("下载包版本与远端声明不一致")
            for rel in ("AGENTS.md", "references/execution.md", "scripts/check.py", "scripts/rules.json"):
                if not (stage / rel).is_file():
                    raise ValueError("下载包缺少必要文件：%s" % rel)
            guard_install(project_root(root))
            if installed_version(root) != local:
                raise ValueError("更新过程中本地版本发生变化，请重新检查")
            # The original directory is retained intact outside skill discovery.
            backup = root.parent / (".dev-standards-backup-%s-%s" % (local, uuid.uuid4().hex))
            root.rename(backup)
            try:
                stage.rename(root)
            except OSError:
                try:
                    backup.rename(root)
                except OSError as rollback:
                    raise OSError("安装及自动恢复失败，原目录保留在 %s：%s" % (backup, rollback)) from rollback
                raise
            result.update(status="updated", backup=str(backup))
    finally:
        lock.rmdir()
    return result


def main():
    parser = argparse.ArgumentParser(description="检查 dev-standards 版本，不同则更新当前手动安装包")
    parser.add_argument("--check-only", action="store_true", help="仅比较版本，不写入安装目录")
    args = parser.parse_args()
    try:
        result = refresh(Path(__file__).absolute().parent.parent, args.check_only)
    except (OSError, ValueError, RuntimeError, BadZipFile) as error:
        print(json.dumps({"status": "error", "message": str(error)}, ensure_ascii=True))
        return 2
    print(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
