#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只读规范定位；命中不是完整规范，也不授予代码执行权限。"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 2 * 1024 * 1024


def link_like(path):
    return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400)


def documents(root):
    """固定入口及一级领域文件；不递归、不跟随链接、不扫描业务文件。"""
    if link_like(root) or link_like(root / "references"):
        raise ValueError("拒绝链接形式的规范目录")
    candidates = [root / "SKILL.md"] + sorted((root / "references").glob("*.md"))
    for path in candidates:
        if link_like(path) or path.resolve().parent not in (root.resolve(), (root / "references").resolve()):
            raise ValueError("拒绝规范路径逃逸：%s" % path.name)
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            raise ValueError("规范文件缺失或超出读取上限：%s" % path.name)
        yield path


def search(root, query, limit=20, context=1):
    terms = query.casefold().split()
    if not terms:
        raise ValueError("关键词不能为空")
    hits = []
    for path in documents(root):
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        heading = ""
        for number, line in enumerate(lines, 1):
            if re.match(r"^#{1,6}\s", line):
                heading = line.lstrip("# ")
            folded = line.casefold()
            if not all(term in folded for term in terms):
                continue
            score = sum(folded.count(term) for term in terms) + (5 if line.startswith("#") else 0)
            hits.append({"path": path.relative_to(root).as_posix(), "line": number,
                         "heading": heading, "text": line,
                         "context": [{"line": i + 1, "text": lines[i]}
                                     for i in range(max(0, number - 1 - context), min(len(lines), number + context))],
                         "score": score})
    hits.sort(key=lambda hit: (-hit["score"], hit["path"], hit["line"]))
    return {"query": query, "total": len(hits), "truncated": len(hits) > limit,
            "results": hits[:limit],
            "guidance": "回到SKILL.md能力路由，阅读命中章节及关联必读规范；无命中不代表无约束。"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="文字或规则编号；空格分词按同行AND匹配，不解释正则")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--context", type=int, default=1)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if not 1 <= args.limit <= 100 or not 0 <= args.context <= 3:
            raise ValueError("limit须为1–100，context须为0–3")
        payload = search(ROOT, args.query, args.limit, args.context)
    except (OSError, UnicodeError, ValueError) as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        else:
            print(str(exc), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for hit in payload["results"]:
            print("%s:%d [%s]" % (hit["path"], hit["line"], hit["heading"]))
            for line in hit["context"]:
                print("  %d: %s" % (line["line"], line["text"]))
        print("共%d处；显示%d处。%s" % (payload["total"], len(payload["results"]), payload["guidance"]))
    return 0 if payload["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
