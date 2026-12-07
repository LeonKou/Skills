#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""四端契约抽取与一致性校验。

做两件事，都不依赖 AI 判断，纯静态扫描：

  边 1  前端调用的 URL  <->  后端注册的路由        差集精确，error
  边 3  数据实体字段    <->  数据库表字段          差集精确，error

边 2（接口响应字段 <-> 实体字段）故意不做硬校验：VO 本来就是实体的子集，
@JsonIgnore、DTO 裁剪、字段重命名都是合法用法，硬比会大面积误报。

命令：
    python contract.py snapshot --root .              建立/更新基线快照
    python contract.py check --root .                 与基线 diff + 一致性校验
    python contract.py check --root . --no-require-log 即使有契约变更也不要求记录
    python contract.py log --root . --slug device-status   按 diff 生成记录骨架（默认预演）
    python contract.py status --root .                快照时间、各端数量、当前 diff

退出码：
    0  通过
    1  有 error 级问题，或契约已变更但没有对应记录
    2  用法错误

契约快照落 <root>/.dev-standards/contract.json，变更记录落 <root>/.dev-standards/changes/。
两者都应提交进仓库，否则跨会话 diff 失效。
"""

import argparse
import hashlib
import json
import os
import re
import sys
import uuid

from path_safety import atomic_write, checked_path, exclusive_write, project_root, relative_path
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
VERSION = "2.1.0"

STORE = ".dev-standards"
SNAPSHOT_NAME = "contract.json"
CHANGES_DIR = "changes"

CODE_EXTS = {".java", ".go", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".py", ".sql", ".html", ".htm"}

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "dist", "build", "out", "target",
    ".venv", "venv", "env", "__pycache__", ".idea", ".vscode", ".workbuddy",
    ".dev-standards", "vendor", "third_party", "coverage", ".next", ".nuxt",
}

TEST_DIR_NAMES = {"test", "tests", "__tests__", "mock", "mocks",
                  "fixtures", "testdata", "spec", "specs"}

AUDIT_COLUMNS = {"id", "create_time", "update_time", "create_by", "update_by",
                 "is_deleted", "version", "tenant_id"}

ENTITY_SKIP_FIELDS = {"serial_version_uid", "class", "this"}

HTTP_METHODS = ("GET", "POST", "PUT", "DELETE", "PATCH", "ANY")


# ------------------------------------------------------------------ 基础

def out(msg=""):
    print(msg)


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def read_text(path):
    return path.read_text(encoding="utf-8-sig")


def to_snake(name):
    """camelCase / PascalCase / deviceID / URL -> snake_case"""
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name)
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s)
    return s.replace("-", "_").lower()


def norm_path(p):
    """路由与前端 URL 归一化：变量段统一成 {var}，去掉 query，统一小写。"""
    p = p.split("?")[0].split("#")[0]
    p = re.sub(r"\$\{[^}]*\}", "{var}", p)
    p = re.sub(r"\{\{[^}]*\}\}", "{var}", p)
    p = re.sub(r"\{[A-Za-z_][\w\-]*\}", "{var}", p)
    p = re.sub(r":[A-Za-z_]\w*", "{var}", p)
    p = re.sub(r"/+", "/", p.strip())
    if len(p) > 1:
        p = p.rstrip("/")
    return p.lower()


def path_match(a, b):
    sa, sb = a.split("/"), b.split("/")
    if len(sa) != len(sb):
        return False
    return all(x == y or x == "{var}" or y == "{var}" for x, y in zip(sa, sb))


def iter_files(root, include_tests=False):
    """遍历代码文件。

    测试/mock/夹具目录按**目录名**相对项目根判断，不看绝对路径——
    否则项目本身放在名为 tests 的目录下时，整棵树会被静默跳过，
    check 报「通过」但实际一个文件都没扫，这是最危险的假通过。
    """
    def walk_error(exc):
        raise exc
    for cur, dirs, files in os.walk(root, onerror=walk_error):
        dirs[:] = [
            d for d in dirs
            if d not in SKIP_DIRS and not d.startswith(".")
            and (include_tests or d.lower() not in TEST_DIR_NAMES)
        ]
        for f in files:
            p = Path(cur) / f
            if p.suffix.lower() not in CODE_EXTS:
                continue
            if f.endswith(".min.js"):
                continue
            yield p


def rel(p, root):
    try:
        return str(Path(p).resolve().relative_to(root)).replace("\\", "/")
    except ValueError:
        return str(p).replace("\\", "/")


def block_after(text, start):
    """从 start 之后第一个 { 开始，返回 (块内容, 块起点, 块终点)。"""
    i = text.find("{", start)
    if i < 0:
        return None, -1, -1
    depth = 0
    j = i
    while j < len(text):
        c = text[j]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[i + 1:j], i + 1, j
        j += 1
    return text[i + 1:], i + 1, len(text)


# ------------------------------------------------------------------ 后端路由

JAVA_CLASS_RE = re.compile(
    r"((?:@\w+(?:\([^)]*\))?\s*)*)public\s+(?:final\s+|abstract\s+)?class\s+(\w+)")
JAVA_MAPPING_RE = re.compile(
    r"@(Get|Post|Put|Delete|Patch|Request)Mapping\b\s*(?:\(([^)]*)\))?")
JAVA_PATH_IN_ARGS = re.compile(r"\"([^\"]*)\"")
JAVA_METHOD_ATTR_RE = re.compile(r"method\s*=\s*(?:RequestMethod\.)?\{?\s*(\w+)")

GO_GROUP_RE = re.compile(r"(\w+)\s*:?=\s*(?:[\w.]+\.)?Group\s*\(\s*\"([^\"]*)\"")
GO_ROUTE_RE = re.compile(
    r"(\w+)\.(GET|POST|PUT|DELETE|PATCH|Any|Handle)\s*\(\s*\"([^\"]*)\"")

NODE_USE_RE = re.compile(r"\b(\w+)\.use\s*\(\s*['\"]([^'\"]*)['\"]\s*,\s*(\w+)")
NODE_ROUTE_RE = re.compile(
    r"\b(\w+)\.(get|post|put|delete|patch|all)\s*\(\s*['\"`]([^'\"`]+)['\"`]")

PY_ROUTER_PREFIX_RE = re.compile(
    r"(\w+)\s*=\s*(?:[\w.]*APIRouter|Blueprint)\s*\([^)]*prefix\s*=\s*['\"]([^'\"]*)['\"]")
PY_INCLUDE_RE = re.compile(
    r"include_router\s*\(\s*(\w+)[^)]*prefix\s*=\s*['\"]([^'\"]*)['\"]")
PY_ROUTE_RE = re.compile(
    r"@(\w+)\.(get|post|put|delete|patch|route)\s*\(\s*['\"]([^'\"]+)['\"]")


def _join(prefix, sub):
    if not prefix:
        return sub or "/"
    if not sub:
        return prefix
    return prefix.rstrip("/") + "/" + sub.lstrip("/")


def routes_java(text, path):
    found = []
    for cm in JAVA_CLASS_RE.finditer(text):
        anns, cls = cm.group(1), cm.group(2)
        class_prefix = ""
        for am in JAVA_MAPPING_RE.finditer(anns):
            if am.group(1) == "Request":
                pm = JAVA_PATH_IN_ARGS.search(am.group(2) or "")
                class_prefix = pm.group(1) if pm else ""
                break
        body, bstart, _ = block_after(text, cm.end())
        if body is None:
            continue
        for mm in JAVA_MAPPING_RE.finditer(body):
            verb, args = mm.group(1), mm.group(2) or ""
            pm = JAVA_PATH_IN_ARGS.search(args)
            sub = pm.group(1) if pm else ""
            if verb == "Request":
                ma = JAVA_METHOD_ATTR_RE.search(args)
                method = ma.group(1).upper() if ma else "ANY"
            else:
                method = verb.upper()
            full = _join(class_prefix, sub)
            found.append({
                "method": method, "path": full, "norm": norm_path(full),
                "file": path, "line": line_of(text, bstart + mm.start()),
                "source": "java", "class": cls,
            })
    return found


def routes_go(text, path):
    groups = {m.group(1): m.group(2) for m in GO_GROUP_RE.finditer(text)}
    found = []
    for m in GO_ROUTE_RE.finditer(text):
        var, verb, p = m.group(1), m.group(2).upper(), m.group(3)
        if verb == "HANDLE":
            method = "ANY"
        elif verb == "ANY":
            method = "ANY"
        else:
            method = verb
        prefix = groups.get(var, "")
        full = _join(prefix, p) if not p.startswith("/") or prefix else p
        if prefix and p.startswith("/"):
            full = prefix.rstrip("/") + p
        complete = bool(p.startswith("/api/") or prefix)
        found.append({
            "method": method, "path": full, "norm": norm_path(full),
            "file": path, "line": line_of(text, m.start()),
            "source": "go", "incomplete": not complete,
        })
    return found


def node_route_matches(text):
    """仅识别有服务端构造依据的接收者，不把 axios.get 当成路由。"""
    receivers = set(re.findall(
        r"\b(\w+)\s*=\s*(?:express\s*\(|(?:express\.)?Router\s*\(|fastify\s*\()", text))
    return [m for m in NODE_ROUTE_RE.finditer(text) if m.group(1) in receivers]


def routes_node(text, path):
    prefixes = {}
    for m in NODE_USE_RE.finditer(text):
        prefixes.setdefault(m.group(3), []).append(m.group(2))
    found = []
    for m in node_route_matches(text):
        var, verb, p = m.group(1), m.group(2).upper(), m.group(3)
        method = "ANY" if verb == "ALL" else verb
        prefix = (prefixes.get(var) or [""])[0]
        full = prefix.rstrip("/") + p if prefix and p.startswith("/") else _join(prefix, p)
        found.append({
            "method": method, "path": full, "norm": norm_path(full),
            "file": path, "line": line_of(text, m.start()),
            "source": "node",
            "incomplete": not (p.startswith("/api/") or bool(prefix)),
        })
    return found


def routes_python(text, path):
    prefixes = {}
    for rx in (PY_ROUTER_PREFIX_RE, PY_INCLUDE_RE):
        for m in rx.finditer(text):
            prefixes.setdefault(m.group(1), m.group(2))
    found = []
    for m in PY_ROUTE_RE.finditer(text):
        var, verb, p = m.group(1), m.group(2).lower(), m.group(3)
        if verb == "route":
            tail = text[m.end():m.end() + 200]
            mm = re.search(r"methods\s*=\s*\[([^\]]*)\]", tail)
            methods = re.findall(r"['\"](\w+)['\"]", mm.group(1)) if mm else ["ANY"]
        else:
            methods = [verb.upper()]
        prefix = prefixes.get(var, "")
        full = _join(prefix, p)
        for method in methods:
            found.append({
                "method": method.upper(), "path": full, "norm": norm_path(full),
                "file": path, "line": line_of(text, m.start()),
                "source": "python",
                "incomplete": not (p.startswith("/api/") or bool(prefix)),
            })
    return found


ROUTE_SCANNERS = {".java": routes_java, ".go": routes_go}
NODE_EXTS = {".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"}


def scan_routes(root, files):
    routes = []
    for p in files:
        ext = p.suffix.lower()
        try:
            text = read_text(p)
        except (OSError, UnicodeError) as exc:
            raise ValueError("读取失败 %s: %s" % (p, exc))
        rp = rel(p, root)
        if ext in ROUTE_SCANNERS:
            routes.extend(ROUTE_SCANNERS[ext](text, rp))
        elif ext in NODE_EXTS:
            routes.extend(routes_node(text, rp))
        elif ext == ".py":
            routes.extend(routes_python(text, rp))
    return routes


# ------------------------------------------------------------------ 表结构

CREATE_TABLE_RE = re.compile(
    r"(?i)create\s+table\s+(?:if\s+not\s+exists\s+)?"
    r"[`\"\[]?(?:[`\"\[]?\w+[`\"\]]?\.)?[`\"\[]?(\w+)[`\"\]]?\s*\(")
COL_DEF_RE = re.compile(
    r"(?im)^\s*`?([A-Za-z_]\w*)`?\s+([A-Za-z]+(?:\s*\(\s*[\d,\s]+\))?(?:\s+unsigned)?)")
ALTER_ADD_RE = re.compile(
    r"(?i)alter\s+table\s+[`\"]?(\w+)[`\"]?\s+add\s+(?:column\s+)?[`\"]?(\w+)[`\"]?")
COL_KEYWORDS = {"PRIMARY", "UNIQUE", "KEY", "INDEX", "CONSTRAINT", "FOREIGN", "CHECK", "FULLTEXT"}


def scan_tables(root, files):
    tables = {}
    for p in files:
        if p.suffix.lower() != ".sql":
            continue
        try:
            text = read_text(p)
        except (OSError, UnicodeError) as exc:
            raise ValueError("读取失败 %s: %s" % (p, exc))
        rp = rel(p, root)
        for m in CREATE_TABLE_RE.finditer(text):
            name = m.group(1).lower()
            start = m.end()
            depth, i = 1, start
            while i < len(text) and depth > 0:
                if text[i] == "(":
                    depth += 1
                elif text[i] == ")":
                    depth -= 1
                i += 1
            blob = text[start:i - 1]
            cols = {}
            for cm in COL_DEF_RE.finditer(blob):
                col = cm.group(1).lower()
                if col.upper() in COL_KEYWORDS:
                    continue
                cols[col] = " ".join(cm.group(2).lower().split())
            tables.setdefault(name, {"name": name, "file": rp,
                                     "line": line_of(text, m.start()), "columns": {}})
            tables[name]["columns"].update(cols)
        for m in ALTER_ADD_RE.finditer(text):
            name, col = m.group(1).lower(), m.group(2).lower()
            if name in tables:
                tables[name]["columns"].setdefault(col, "added-by-alter")
    return sorted(tables.values(), key=lambda t: t["name"])


# ------------------------------------------------------------------ 实体

JAVA_TABLE_RE = re.compile(r"@(?:TableName|Table)\s*\(\s*(?:name\s*=\s*)?\"([^\"]+)\"")
JAVA_FIELD_RE = re.compile(
    r"(?:@\w+(?:\([^)]*\))?\s*)*private\s+(?!static\b)[\w.<>\[\],\s]+\s+(\w+)\s*[;=]")
JAVA_COLUMN_RE = re.compile(r"@(?:TableField|Column)\s*\(\s*(?:value\s*=\s*|name\s*=\s*)?\"([^\"]+)\"")

GO_STRUCT_RE = re.compile(r"type\s+(\w+)\s+struct\s*\{")
GO_FIELD_RE = re.compile(r"^\s*(\w+)\s+[\w\.\*\[\]]+\s+`([^`]*)`", re.M)
GO_TABLE_FUNC_RE = re.compile(r"func\s*\(\s*\w*\s*(\w+)\s*\)\s*TableName\s*\(\s*\)\s*string\s*\{\s*return\s*\"([^\"]+)\"")

PY_CLASS_RE = re.compile(r"^([ \t]*)class\s+(\w+)\s*\(([^)]*)\)\s*:", re.M)
PY_TABLENAME_RE = re.compile(r"__tablename__\s*=\s*['\"](\w+)['\"]")
PY_COLUMN_RE = re.compile(r"^[ \t]+(\w+)[ \t]*=[ \t]*(?:Column|mapped_column)[ \t]*\(", re.M)
PY_ANNO_RE = re.compile(
    r"^[ \t]+(\w+)[ \t]*:[ \t]*[\w\[\]\.\|]+(?:[ \t]*=[ \t]*Field\([^)]*\))?", re.M)
PY_ALIAS_RE = re.compile(r"alias\s*=\s*['\"]([\w]+)['\"]")


def indent_block(text, line_start, indent):
    """Python 没有花括号，按缩进取类体。返回 (块内容, 块起始绝对偏移)。"""
    lines = text[line_start:].splitlines(keepends=True)
    if not lines:
        return "", line_start
    pos = line_start + len(lines[0])
    out = []
    for ln in lines[1:]:
        if not ln.strip():
            out.append(ln)
            pos += len(ln)
            continue
        if len(ln) - len(ln.lstrip()) <= indent:
            break
        out.append(ln)
        pos += len(ln)
    return "".join(out), line_start + len(lines[0])

NODE_ENTITY_RE = re.compile(r"@Entity\s*\(\s*(?:['\"]([\w]+)['\"]|\{[^}]*name\s*:\s*['\"]([\w]+)['\"])")
NODE_COLUMN_RE = re.compile(r"@Column\s*\(\s*(?:\{[^}]*name\s*:\s*['\"]([\w]+)['\"]|['\"]([\w]+)['\"]|name\s*:\s*['\"]([\w]+)['\"])")


def entities_java(text, path):
    found = []
    for cm in JAVA_CLASS_RE.finditer(text):
        body, bstart, _ = block_after(text, cm.end())
        if body is None:
            continue
        tm = JAVA_TABLE_RE.search(text[max(0, cm.start() - 300):cm.end()])
        table = tm.group(1) if tm else ""
        fields = []
        field_lines = {}
        for fm in JAVA_FIELD_RE.finditer(body):
            name = fm.group(1)
            if name.lower() in ENTITY_SKIP_FIELDS:
                continue
            # 注解被 JAVA_FIELD_RE 一起吃进了 match，要把 private 之前那段取出来
            mtext = fm.group(0)
            priv = mtext.find("private")
            ann = mtext[:priv] if priv > 0 else ""
            # 再拼上紧邻的上一段，避免把上一个字段的注解错误沿用过来
            seg_start = max(
                body.rfind(";", 0, fm.start()),
                body.rfind("{", 0, fm.start()),
                body.rfind("}", 0, fm.start()),
            ) + 1
            pre = body[seg_start:fm.start()] + ann
            if re.search(r"@TableField\s*\([^)]*exist\s*=\s*false", pre):
                continue
            if re.search(r"@(?:Transient|JsonIgnore|JsonBackReference)\b", pre):
                continue
            if "transient" in pre.lower():
                continue
            colm = None
            for cm2 in JAVA_COLUMN_RE.finditer(pre):
                colm = cm2.group(1)
            fname = to_snake(colm) if colm else to_snake(name)
            fields.append(fname)
            field_lines[fname] = line_of(text, bstart + fm.start() + max(0, priv))
        if fields:
            found.append({"name": cm.group(2), "table": table.lower(),
                          "fields": sorted(set(fields)), "field_lines": field_lines,
                          "file": path, "line": line_of(text, cm.start()), "source": "java"})
    return found


def entities_go(text, path):
    found = []
    table_map = {m.group(1): m.group(2).lower() for m in GO_TABLE_FUNC_RE.finditer(text)}
    for sm in GO_STRUCT_RE.finditer(text):
        cls = sm.group(1)
        body, bstart, _ = block_after(text, sm.end() - 1)
        if body is None:
            continue
        fields = []
        field_lines = {}
        for fm in GO_FIELD_RE.finditer(body):
            tag = fm.group(2)
            dm = re.search(r'db:"([^",]+)"', tag)
            jm = re.search(r'json:"([^",]+)"', tag)
            raw = dm.group(1) if dm else (jm.group(1) if jm else fm.group(1))
            if raw in ("-", ""):
                continue
            fname = to_snake(raw)
            fields.append(fname)
            field_lines[fname] = line_of(text, bstart + fm.start())
        if fields:
            found.append({"name": cls, "table": table_map.get(cls, ""),
                          "fields": sorted(set(fields)), "field_lines": field_lines,
                          "file": path, "line": line_of(text, sm.start()), "source": "go"})
    return found


def entities_python(text, path):
    found = []
    for cm in PY_CLASS_RE.finditer(text):
        indent = len(cm.group(1))
        cls, bases = cm.group(2), cm.group(3)
        line_start = cm.start()
        body, bstart = indent_block(text, line_start, indent)
        if not body:
            continue
        tm = PY_TABLENAME_RE.search(body)
        table = tm.group(1).lower() if tm else ""
        fields = set()
        field_lines = {}
        for rx in (PY_COLUMN_RE, PY_ANNO_RE):
            for fm in rx.finditer(body):
                name = fm.group(1)
                if name.startswith("__"):
                    continue
                line_end = body.find("\n", fm.start())
                tail = body[fm.start():line_end if line_end > 0 else fm.end() + 120]
                am = PY_ALIAS_RE.search(tail)
                fname = to_snake(am.group(1) if am else name)
                fields.add(fname)
                field_lines.setdefault(fname, line_of(text, bstart + fm.start()))
        if fields and ("Base" in bases or "Model" in bases or table):
            found.append({"name": cls, "table": table, "fields": sorted(fields),
                          "field_lines": field_lines, "file": path,
                          "line": line_of(text, cm.start()), "source": "python"})
    return found


def entities_node(text, path):
    em = NODE_ENTITY_RE.search(text)
    if not em:
        return []
    table = (em.group(1) or em.group(2) or "").lower()
    fields = set()
    column_re = re.compile(r"@(?:Column|PrimaryColumn|PrimaryGeneratedColumn)\s*\(([^)]*)\)\s*(?:(?:public|private|protected|readonly|declare)\s+)*([A-Za-z_]\w*)[!?]?\s*:")
    for cm in column_re.finditer(text):
        alias = re.search(r"\bname\s*:\s*['\"]([\w]+)['\"]", cm.group(1))
        fields.add(to_snake(alias.group(1) if alias else cm.group(2)))
    if not fields:
        return []
    return [{"name": "entity", "table": table, "fields": sorted(fields),
             "file": path, "line": line_of(text, em.start()), "source": "node"}]


def scan_entities(root, files):
    found = []
    for p in files:
        ext = p.suffix.lower()
        if ext not in (".java", ".go", ".py") + tuple(NODE_EXTS):
            continue
        try:
            text = read_text(p)
        except (OSError, UnicodeError) as exc:
            raise ValueError("读取失败 %s: %s" % (p, exc))
        rp = rel(p, root)
        if ext == ".java":
            found.extend(entities_java(text, rp))
        elif ext == ".go":
            found.extend(entities_go(text, rp))
        elif ext == ".py":
            found.extend(entities_python(text, rp))
        else:
            found.extend(entities_node(text, rp))
    return found


# ------------------------------------------------------------------ 前端调用

FE_STR_RE = re.compile(r"""["'`](/[^"'`\s]{1,200})["'`]""")
FE_METHOD_HINTS = (
    (re.compile(r"\.(get|post|put|delete|patch)\s*\(\s*$", re.I), None),
)


def _fe_method(before):
    head = before[-160:]
    m = re.search(r"\.(get|post|put|delete|patch)\s*\(\s*$", head, re.I)
    if m:
        return m.group(1).upper()
    m = re.search(r"method\s*[:=]\s*['\"](\w+)['\"]", head, re.I)
    if m:
        return m.group(1).upper()
    m = re.search(r"\.open\s*\(\s*['\"](\w+)['\"]\s*,\s*$", head, re.I)
    if m:
        return m.group(1).upper()
    return ""


def scan_frontend(root, files):
    """抽前端发起的调用（浏览器侧）。

    Node 文件既可能是前端脚本，也可能是 express 路由定义。路由模块里的
    `router.get('/api/...', handler)` 长得和前端调用一模一样，如果一并算成
    前端调用，会凭空多出「前端调了某接口」并在后端缺路由时误报 CF01。
    所以：能认出路由声明的 Node 文件按后端处理，跳过前端采集。
    """
    calls = []
    for p in files:
        ext = p.suffix.lower()
        if ext not in (".html", ".htm") + tuple(NODE_EXTS):
            continue
        try:
            text = read_text(p)
        except (OSError, UnicodeError) as exc:
            raise ValueError("读取失败 %s: %s" % (p, exc))
        server_lines = {line_of(text, m.start()) for m in node_route_matches(text)} if ext in NODE_EXTS else set()
        rp = rel(p, root)
        for m in FE_STR_RE.finditer(text):
            ln = line_of(text, m.start())
            lines = text.splitlines()
            if ln in server_lines or any("dev-standards:ignore" in lines[i] for i in (ln - 2, ln - 1) if 0 <= i < len(lines)):
                continue
            raw = m.group(1)
            if not raw.startswith("/api/"):
                continue
            before = text[max(0, m.start() - 200):m.start()]
            dynamic = ("${" in raw or "{{" in raw or "`" in text[m.start():m.end()])
            calls.append({
                "url": raw.split("?")[0], "norm": norm_path(raw),
                "method": _fe_method(before), "file": rp,
                "line": line_of(text, m.start()), "dynamic": dynamic,
            })
    seen, uniq = set(), []
    for c in calls:
        key = (c["norm"], c["method"], c["file"], c["line"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(c)
    return uniq


# ------------------------------------------------------------------ 状态与快照

def build_state(root, include_tests=False):
    files = list(iter_files(root, include_tests))
    return {
        "version": VERSION,
        "generated": datetime.now().isoformat(timespec="seconds"),
        "root": str(root),
        "counts": {},
        "routes": scan_routes(root, files),
        "tables": scan_tables(root, files),
        "entities": scan_entities(root, files),
        "frontend": scan_frontend(root, files),
    }


def with_counts(state):
    state = dict(state)
    state["counts"] = {
        "routes": len(state["routes"]),
        "tables": len(state["tables"]),
        "entities": len(state["entities"]),
        "frontend": len(state["frontend"]),
    }
    return state


def empty_note(state):
    """一个文件都没抽到时给出提示，避免「什么都没扫 = 通过」的假通过。"""
    if sum(state["counts"].values()) == 0:
        return ("没有抽到任何路由/表/实体/前端调用。确认 --root 指对了；"
                "若代码在 test/mock/fixtures 目录下，加 --include-tests 重跑。")
    return ""


def store_dir(root):
    return checked_path(root, root / STORE, kind="dir")


def snapshot_path(root):
    return checked_path(root, store_dir(root) / SNAPSHOT_NAME)


def load_snapshot(root):
    p = snapshot_path(root)
    if not p.is_file():
        return None
    try:
        state = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(state, dict) or any(not isinstance(state.get(k), list) for k in ("routes", "tables", "entities", "frontend")):
            raise ValueError("快照结构不合法")
        return state
    except (OSError, ValueError) as e:
        raise ValueError("快照读取失败，拒绝当作不存在：%s" % e)


def write_snapshot(root, state):
    p = snapshot_path(root)
    atomic_write(root, p,
                 json.dumps(with_counts(state), ensure_ascii=False, indent=2).encode("utf-8"))
    return p


# ------------------------------------------------------------------ 一致性

def consistency(state):
    """返回 [(code, level, message, where, suggest)]"""
    res = []
    routes = [r for r in state["routes"] if not r.get("incomplete")]

    for c in state["frontend"]:
        cands = [r for r in routes if path_match(c["norm"], r["norm"])]
        if not cands:
            res.append((
                "CF01", "error",
                "前端调用 %s %s，后端没有匹配的路由" % (c["method"] or "", c["url"]),
                "%s:%d" % (c["file"], c["line"]),
                "确认接口是否已删除或改名；若路径是动态拼接，加 dev-standards:ignore 豁免",
            ))
            continue
        if c["method"] and not any(r["method"] in (c["method"], "ANY") for r in cands):
            res.append((
                "CF02", "info",
                "前端用 %s 调 %s，后端只注册了 %s" % (
                    c["method"], c["url"], "/".join(sorted({r["method"] for r in cands}))),
                "%s:%d" % (c["file"], c["line"]),
                "核对 HTTP 方法；若前端方法在封装层传入则可忽略",
            ))

    tables = {t["name"].lower(): t for t in state["tables"]}
    for e in state["entities"]:
        tname = (e.get("table") or "").lower()
        if not tname:
            continue
        t = tables.get(tname)
        if not t:
            res.append((
                "CF05", "error",
                "实体 %s 映射的表 %s 不存在于任何 DDL" % (e["name"], tname),
                "%s:%d" % (e["file"], e["line"]),
                "补建表语句，或修正实体上的表名映射",
            ))
            continue
        cols = {c.lower() for c in t["columns"]}
        efields = {f for f in e["fields"]}
        flines = e.get("field_lines") or {}
        for f in sorted(efields - cols - ENTITY_SKIP_FIELDS):
            res.append((
                "CF03", "error",
                "实体 %s 的字段 %s 在表 %s 中不存在" % (e["name"], f, tname),
                "%s:%d" % (e["file"], flines.get(f, e["line"])),
                "在 DDL 中补列（或 ALTER TABLE），或在实体上标注非持久化字段",
            ))
        for c in sorted(cols - efields - AUDIT_COLUMNS):
            res.append((
                "CF04", "info",
                "表 %s 的列 %s 在实体 %s 中没有对应字段" % (tname, c, e["name"]),
                "%s:%d" % (t["file"], t["line"]),
                "确认是不需要映射，还是漏了字段",
            ))
    return res


# ------------------------------------------------------------------ diff

def index_routes(state):
    return {("%s %s" % (r["method"], r["norm"])): r for r in state["routes"]}


def index_entities(state):
    return {e["name"]: e for e in state["entities"]}


def index_tables(state):
    return {t["name"]: t for t in state["tables"]}


def index_frontend(state):
    out_ = {}
    for c in state["frontend"]:
        key = "%s %s" % (c["method"] or "-", c["norm"])
        out_.setdefault(key, []).append(c)
    return out_


def diff_contract(old, new):
    d = {
        "routes_added": [], "routes_removed": [],
        "tables_added": [], "tables_removed": [],
        "columns_added": [], "columns_removed": [],
        "entity_fields_added": [], "entity_fields_removed": [],
        "entities_added": [], "entities_removed": [], "entity_tables_changed": [],
        "frontend_added": [], "frontend_removed": [],
    }
    if not old:
        return d

    o, n = index_routes(old), index_routes(new)
    d["routes_added"] = [n[k] for k in sorted(set(n) - set(o))]
    d["routes_removed"] = [o[k] for k in sorted(set(o) - set(n))]

    ot, nt = index_tables(old), index_tables(new)
    d["tables_added"] = [nt[k] for k in sorted(set(nt) - set(ot))]
    d["tables_removed"] = [ot[k] for k in sorted(set(ot) - set(nt))]
    for name in set(ot) & set(nt):
        oc, nc = set(ot[name]["columns"]), set(nt[name]["columns"])
        d["columns_added"] += [(name, c) for c in sorted(nc - oc)]
        d["columns_removed"] += [(name, c) for c in sorted(oc - nc)]

    oe, ne = index_entities(old), index_entities(new)
    d["entities_added"] = [ne[k] for k in sorted(set(ne) - set(oe))]
    d["entities_removed"] = [oe[k] for k in sorted(set(oe) - set(ne))]
    for name in set(oe) & set(ne):
        if oe[name].get("table") != ne[name].get("table"):
            d["entity_tables_changed"].append((name, oe[name].get("table"), ne[name].get("table")))
        of, nf = set(oe[name]["fields"]), set(ne[name]["fields"])
        d["entity_fields_added"] += [(name, f) for f in sorted(nf - of)]
        d["entity_fields_removed"] += [(name, f) for f in sorted(of - nf)]

    of_, nf_ = index_frontend(old), index_frontend(new)
    d["frontend_added"] = [nf_[k][0] for k in sorted(set(nf_) - set(of_))]
    d["frontend_removed"] = [of_[k][0] for k in sorted(set(of_) - set(nf_))]
    return d


def has_change(d):
    return any(v for v in d.values())


def diff_lines(d):
    lines = []
    for r in d["routes_added"]:
        lines.append("  新增路由  %-6s %s" % (r["method"], r["path"]))
    for r in d["routes_removed"]:
        lines.append("  删除路由  %-6s %s" % (r["method"], r["path"]))
    for t in d["tables_added"]:
        lines.append("  新增表    %s（%d 列）" % (t["name"], len(t["columns"])))
    for t in d["tables_removed"]:
        lines.append("  删除表    %s" % t["name"])
    for t, c in d["columns_added"]:
        lines.append("  新增列    %s.%s" % (t, c))
    for t, c in d["columns_removed"]:
        lines.append("  删除列    %s.%s" % (t, c))
    for e in d["entities_added"]:
        lines.append("  新增实体  %s" % e["name"])
    for e in d["entities_removed"]:
        lines.append("  删除实体  %s" % e["name"])
    for en, before, after in d.get("entity_tables_changed", []):
        lines.append("  实体表映射  %s: %s -> %s" % (en, before, after))
    for en, f in d["entity_fields_added"]:
        lines.append("  新增字段  %s.%s" % (en, f))
    for en, f in d["entity_fields_removed"]:
        lines.append("  删除字段  %s.%s" % (en, f))
    for c in d["frontend_added"]:
        lines.append("  新增前端调用  %s %s (%s:%d)" % (
            c["method"] or "-", c["url"], c["file"], c["line"]))
    for c in d["frontend_removed"]:
        lines.append("  前端调用消失  %s %s" % (c["method"] or "-", c["url"]))
    return lines


# ------------------------------------------------------------------ 变更记录

STATE_MARK = "contract-state:"


def state_hash(state):
    """契约指纹：只算契约要素，不含文件位置与生成时间。
    记录里写入这个指纹，check 据此判断「当前状态是否已被某份记录封存」，
    比按日期判断精确——同一天改两批，第二批不会被旧记录蒙过去。"""
    core = {
        "routes": sorted("%s %s" % (r["method"], r["norm"]) for r in state["routes"]),
        "tables": sorted("%s:%s" % (t["name"], ",".join(sorted(t["columns"])))
                         for t in state["tables"]),
        "entities": sorted("%s:%s:%s" % (e["name"], e.get("table", ""), ",".join(sorted(e["fields"])))
                           for e in state["entities"]),
        "frontend": sorted("%s %s" % (c["method"] or "-", c["norm"])
                           for c in state["frontend"]),
    }
    raw = json.dumps(core, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def change_files(root):
    d = checked_path(root, store_dir(root) / CHANGES_DIR, kind="dir")
    if not d.is_dir():
        return []
    return sorted(checked_path(root, p) for p in d.glob("*.md"))


def today_logs(root):
    stamp = datetime.now().strftime("%Y-%m-%d")
    return [p for p in change_files(root) if p.name.startswith(stamp)]


def records_covering(root, h):
    """找出封存了指定契约指纹的记录。"""
    hits = []
    for p in change_files(root):
        try:
            if ("%s %s" % (STATE_MARK, h)) in p.read_text(encoding="utf-8"):
                hits.append(p)
        except (OSError, UnicodeError) as exc:
            raise ValueError("读取失败 %s: %s" % (p, exc))
    return hits


def record_skeleton(state, d, findings, slug):
    now = datetime.now()
    L = []
    L.append("# 契约变更记录 %s" % now.strftime("%Y-%m-%d %H:%M"))
    L.append("")
    L.append("<!-- %s %s -->" % (STATE_MARK, state_hash(state)))
    L.append("")
    L.append("> 骨架由 `contract.py log` 从快照 diff 生成，**不要删掉待处理项，也不要删掉上面的指纹**。")
    L.append("> 补充「为什么改」和「哪端还没跟上」，这两样脚本算不出来。")
    L.append("")
    L.append("## 一、本次契约变更")
    L.append("")
    lines = diff_lines(d)
    if lines:
        for ln in lines:
            L.append("- " + ln.strip())
    else:
        L.append("（无契约变更：本次只改了实现细节、样式或注释）")
    L.append("")
    L.append("## 二、待处理（一致性校验输出，改完逐项勾掉）")
    L.append("")
    errs = [f for f in findings if f[1] == "error"]
    if errs:
        for code, level, msg, where, suggest in errs:
            L.append("- [ ] `%s` %s（%s）" % (code, msg, where))
            if suggest:
                L.append("      -> %s" % suggest)
    else:
        L.append("（当前无 error 级不对齐）")
    L.append("")
    L.append("## 三、为什么改")
    L.append("")
    L.append("（一句话说明业务意图，例：设备列表要展示在线状态，新增 deviceStatus 字段）")
    L.append("")
    L.append("## 四、各端跟进状态")
    L.append("")
    L.append("| 端 | 状态 | 说明 |")
    L.append("|---|---|---|")
    L.append("| 数据库 | 待确认 | |")
    L.append("| 数据实体 | 待确认 | |")
    L.append("| 后端接口 | 待确认 | |")
    L.append("| 前端页面 | 待确认 | |")
    L.append("")
    L.append("## 五、遗留到下次")
    L.append("")
    L.append("（本次没做完、下次必须接上的，写在这里；没有就删掉本节）")
    L.append("")
    return "\n".join(L)


def new_record_path(root, slug):
    if (not isinstance(slug, str) or not 1 <= len(slug) <= 64
            or not re.fullmatch(r"[A-Za-z0-9_\-\u3400-\u4dbf\u4e00-\u9fff]+", slug)
            or len(relative_path(slug).parts) != 1):
        raise ValueError("slug 必须为 1—64 字符的中文、英文、数字、连字符或下划线安全单文件名")
    d = checked_path(root, store_dir(root) / CHANGES_DIR, kind="dir", write=True)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S-%f")
    return checked_path(root, d / ("%s-%s-%s.md" % (stamp, slug, uuid.uuid4().hex)), write=True)


# ------------------------------------------------------------------ 命令

def cmd_snapshot(root, args):
    state = with_counts(build_state(root, args.include_tests))
    old = load_snapshot(root)
    d = diff_contract(old, state) if old else {}
    p = write_snapshot(root, state)
    out("契约快照已写入 %s" % rel(p, root))
    out("  路由 %d / 表 %d / 实体 %d / 前端调用 %d" % (
        state["counts"]["routes"], state["counts"]["tables"],
        state["counts"]["entities"], state["counts"]["frontend"]))
    note = empty_note(state)
    if note:
        out("")
        out("注意：%s" % note)
    if old and has_change(d):
        out("")
        out("与上一版快照相比：")
        for line in diff_lines(d):
            out(line)
    return 0


def cmd_check(root, args):
    old = load_snapshot(root)
    state = with_counts(build_state(root, args.include_tests))
    if empty_note(state):
        raise ValueError(empty_note(state))
    findings = consistency(state)
    d = diff_contract(old, state) if old else {}
    changed = has_change(d)
    h = state_hash(state)
    covering = records_covering(root, h)

    errs = [f for f in findings if f[1] == "error"]
    infos = [f for f in findings if f[1] == "info"]
    missing_log = bool(old) and changed and not covering and args.require_log

    if args.json:
        out(json.dumps({
            "version": VERSION,
            "counts": state["counts"],
            "state_hash": h,
            "note": empty_note(state),
            "has_snapshot": bool(old),
            "contract_changed": changed,
            "change_log": [rel(p, root) for p in covering],
            "require_log": args.require_log,
            "passed": not errs and not missing_log,
            "findings": [
                {"code": c, "level": l, "message": m, "where": w, "suggest": s}
                for c, l, m, w, s in findings
            ],
            "diff": d if changed else {},
        }, ensure_ascii=False, indent=2))
        return 1 if (errs or missing_log) else 0

    out("dev-standards 契约一致性检查 v%s" % VERSION)
    out("扫描：路由 %d / 表 %d / 实体 %d / 前端调用 %d" % (
        state["counts"]["routes"], state["counts"]["tables"],
        state["counts"]["entities"], state["counts"]["frontend"]))
    note = empty_note(state)
    if note:
        out("")
        out("注意：%s" % note)
    if not old:
        out("")
        out("尚无基线快照。先跑一次 snapshot 建立基线，之后的 check 才有 diff 可比。")
    out("")

    if changed:
        out("契约变更（相对快照）：")
        for line in diff_lines(d):
            out(line)
        out("")

    if findings:
        for code, level, msg, where, suggest in findings:
            tag = "error" if level == "error" else " info"
            out("[%s] %-5s %s" % (tag, code, msg))
            out("        位置  %s" % where)
            if suggest:
                out("        改法  %s" % suggest)
            out("")
    else:
        out("一致性：未发现不对齐。")
        out("")

    if old and changed:
        if covering:
            out("契约指纹 %s 已由记录封存：%s" % (
                h, ", ".join(rel(p, root) for p in covering)))
        elif missing_log:
            out("契约指纹 %s 还没有任何记录封存当前状态。" % h)
            out("  生成骨架：python contract.py log --root %s --slug <简短描述>" % rel(root, root))
        out("")

    out("-" * 60)
    if errs or missing_log:
        parts = []
        if errs:
            parts.append("error %d 个" % len(errs))
        if missing_log:
            parts.append("缺变更记录")
        out("未通过：%s。修完或记录豁免理由前，不要声称已完成。" % "，".join(parts))
        return 1
    out("通过：error 0 个，info %d 个（info 不阻断）。" % len(infos))
    return 0


def cmd_log(root, args):
    p = new_record_path(root, args.slug)
    if args.apply and args.snapshot:
        checked_path(root, snapshot_path(root), write=True)
    old = load_snapshot(root)
    state = with_counts(build_state(root, args.include_tests))
    if empty_note(state):
        raise ValueError(empty_note(state))
    findings = consistency(state)
    d = diff_contract(old, state) if old else {}
    content = record_skeleton(state, d, findings, args.slug)
    if args.apply:
        exclusive_write(root, p, content.encode("utf-8"))
        out("已写入 %s" % rel(p, root))
        if args.snapshot:
            sp = write_snapshot(root, state)
            out("基线已推进：%s（下次 diff 从此刻算起）" % rel(sp, root))
        else:
            out("基线未更新（--no-snapshot）；下次 check 仍会算进这次的 diff。")
        out("接下来：补「为什么改」与各端跟进状态，然后重跑 check。")
        return 0
    out("将写入 %s" % rel(p, root))
    out("")
    out(content)
    out("")
    out("以上为预演。确认后加 --apply 实际写入。")
    return 0


def cmd_status(root, args):
    old = load_snapshot(root)
    state = with_counts(build_state(root, args.include_tests))
    out("项目根：%s" % root)
    out("当前扫描：路由 %d / 表 %d / 实体 %d / 前端调用 %d" % (
        state["counts"]["routes"], state["counts"]["tables"],
        state["counts"]["entities"], state["counts"]["frontend"]))
    note = empty_note(state)
    if note:
        out("注意：%s" % note)
    if old:
        out("基线快照：%s（%s）" % (SNAPSHOT_NAME, old.get("generated", "?")))
        d = diff_contract(old, state)
        if has_change(d):
            out("相对基线有变更：")
            for line in diff_lines(d):
                out(line)
        else:
            out("相对基线无变更。")
    else:
        out("基线快照：无（先跑 snapshot）")
    logs = change_files(root)
    out("变更记录：%d 份%s" % (len(logs), "" if not logs else "，最近 " + logs[-1].name))
    return 0


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="四端契约抽取与一致性校验")
    ap.add_argument("cmd", choices=["snapshot", "check", "log", "status"])
    ap.add_argument("--root", default=".", help="项目根目录，默认当前目录")
    ap.add_argument("--json", action="store_true", help="check 输出机器可读 JSON")
    ap.add_argument("--slug", default="change", help="变更记录文件名后缀")
    ap.add_argument("--apply", action="store_true", help="log 实际写入；不加则预演")
    ap.add_argument("--no-require-log", dest="require_log", action="store_false",
                    help="契约变了也不要求写记录（默认要求）")
    ap.add_argument("--no-snapshot", dest="snapshot", action="store_false",
                    help="log --apply 时不推进基线（默认会推进）")
    ap.add_argument("--include-tests", action="store_true", help="连测试/mock 目录一起扫")
    args = ap.parse_args()

    handlers = {"snapshot": cmd_snapshot, "check": cmd_check,
                "log": cmd_log, "status": cmd_status}
    try:
        root = project_root(args.root)
        return handlers[args.cmd](root, args)
    except (OSError, ValueError) as exc:
        if args.json:
            out(json.dumps({"version": VERSION, "passed": False,
                            "infrastructure_errors": [{"code": "CONTRACT_SCAN_FAILED", "message": str(exc)}]},
                           ensure_ascii=False))
        else:
            out("操作失败：%s" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
