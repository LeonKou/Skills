#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dev-standards 规范门禁检查。

纯标准库，无第三方依赖，Windows / macOS / Linux 通用。

用法：
    python check.py <文件或目录> [更多路径...] [--json] [--min-level info|error]
    python check.py --where            # 打印本脚本与规则表的绝对路径，供任意目录下调用

退出码：
    0  无 error 级违规（可以交付）
    1  存在 error 级违规（不得声称完成）
    2  用法或基础设施错误（路径/读取/规则配置/检查器失败均不能当成通过）

Skill 无论装在全局（~/.claude/skills/...）还是项目内（.claude/skills/...），
本脚本都用自身位置定位 rules.json，不依赖当前工作目录。复制整个目录即可使用。
"""

import argparse
import fnmatch
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
RULES_PATH = HERE / "rules.json"
VERSION = "2.1.0"

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "dist", "build", "out",
    ".venv", "venv", "env", "__pycache__", ".workbuddy", ".idea", ".vscode",
    ".mypy_cache", ".pytest_cache", "target", "bin", "obj",
}

# 本 Skill 的回归夹具是「故意违规」的样例，永远不参与自扫描，
# 否则 --include-skill 会把它们当成真实违规报出来。
SKIP_IN_SKILL = {"tests"}

EXT_TYPE = {
    ".sql": "sql",
    ".java": "java",
    ".go": "go",
    ".js": "node", ".mjs": "node", ".cjs": "node", ".jsx": "node",
    ".ts": "node", ".tsx": "node",
    ".py": "python",
    ".yml": "yml", ".yaml": "yml",
}

# api 类规则会作用在这些代码文件上
API_HOST_TYPES = {"java", "go", "node", "python"}

IGNORE_MARK = "dev-standards:ignore"

PREDICATES = {
    "add", "get", "getlist", "update", "delete", "create", "save",
    "modify", "query", "remove", "batchdelete", "insert", "edit", "set",
}

REQUIRED_COLUMNS = ("id", "create_time", "update_time")

BOOL_CANDIDATE_WORDS = {
    "enabled", "deleted", "online", "active", "valid", "default",
    "locked", "finished", "published", "read", "checked", "success",
    "visible", "disabled", "expired",
}

PK_ALLOWED_TYPES = ("binary(16)",)


# ---------------------------------------------------------------- 基础工具

def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def get_line(lines, n):
    if 1 <= n <= len(lines):
        return lines[n - 1].rstrip()
    return ""


def is_ignored(lines, n):
    line = get_line(lines, n)
    return IGNORE_MARK in line or (n > 1 and IGNORE_MARK in get_line(lines, n - 1))


def classify(path):
    ext = path.suffix.lower()
    out = set()
    t = EXT_TYPE.get(ext)
    if t:
        out.add(t)
    return out


def applies(rule_types, file_types):
    rt = set(rule_types)
    if "api" in rt:
        # api 类规则作用在各语言的路由定义上
        return bool(file_types & API_HOST_TYPES)
    return bool(rt & file_types)


class InfrastructureError(Exception):
    def __init__(self, code, message, file="", rule=""):
        super().__init__(message)
        self.detail = {"code": code, "message": message,
                       "file": str(file), "rule": rule}


def read_text(path):
    return path.read_text(encoding="utf-8-sig")


def walk_error(error):
    raise InfrastructureError("SCAN_FAILED", "目录遍历失败：%s" % error,
                              getattr(error, "filename", ""))


def iter_files(targets, include_skill=False):
    for t in targets:
        p = Path(t)
        if p.is_file():
            yield p
        elif p.is_dir():
            for root, dirs, files in os.walk(p, onerror=walk_error):
                cur = Path(root)
                dirs[:] = [
                    d for d in dirs
                    if d not in SKIP_DIRS and not d.startswith(".")
                    and not (not include_skill and (cur / d).resolve() == SKILL_DIR)
                    and not (d in SKIP_IN_SKILL and cur.resolve() == SKILL_DIR)
                ]
                for f in files:
                    if f.startswith("."):
                        continue
                    yield cur / f
        else:
            raise InfrastructureError("PATH_UNAVAILABLE", "路径不可用：%s" % t, t)


# ---------------------------------------------------------------- custom 检查器

API_PATH_RE = re.compile(r"""["'`](/api/[^"'`\s]*)""")

# 路由声明上下文里的字符串（能抓到 "/add" 这类短路径）。
# 只取含 "/" 的值，避免把 dict.get("userName") 这类普通调用当成路由。
ROUTE_CALL_RE = re.compile(
    r"""(?:Mapping\s*\(\s*(?:value\s*=\s*|path\s*=\s*)?
        |\.(?:GET|POST|PUT|DELETE|PATCH|get|post|put|delete|patch)\s*\(\s*
        |\.(?:HandleFunc|Handle)\s*\(\s*
        )["'`]([^"'`]+)["'`]""",
    re.X,
)


def _split_path(p):
    if "?" in p:
        p = p.split("?", 1)[0]
    return p


def _segments(p):
    return [s for s in p.split("/") if s]


def _iter_api_paths(text):
    """产出 (line_no, raw, path)。两个来源合并去重：/api/ 字面量 + 路由声明串。"""
    seen = set()
    for m in API_PATH_RE.finditer(text):
        raw = m.group(1)
        ln = line_of(text, m.start())
        key = (ln, raw)
        if key in seen:
            continue
        seen.add(key)
        yield ln, m.group(0), _split_path(raw)
    for m in ROUTE_CALL_RE.finditer(text):
        raw = m.group(1)
        if "/" not in raw:
            continue
        ln = line_of(text, m.start(1))
        key = (ln, raw)
        if key in seen:
            continue
        seen.add(key)
        yield ln, raw, _split_path(raw)


def fn_api_path(text, rule):
    """路由路径检查。四种 mode：camel / underscore / predicate / pathvar"""
    mode = rule["check"].get("mode")
    out = []
    for ln, raw, path in _iter_api_paths(text):
        segs = _segments(path)
        body = [s for s in segs if not (s.startswith("{") and s.endswith("}"))]

        if mode == "camel":
            bad = [s for s in body if re.search(r"[A-Z]", s)]
            if bad:
                out.append((ln, raw,
                            "路由段出现大写字母：%s。路由必须全小写" % ", ".join(bad),
                            "改为连字符小写，如 %s" % re.sub(r"(?<!^)(?=[A-Z])", "-", bad[0]).lower()))
        elif mode == "underscore":
            bad = [s for s in body if "_" in s]
            if bad:
                out.append((ln, raw,
                            "路由段含下划线：%s" % ", ".join(bad),
                            "多单词用连字符，如 device-manage"))
        elif mode == "predicate":
            bad = [s for s in body if s.lower() in PREDICATES]
            if bad:
                out.append((ln, raw,
                            "路由中出现谓词段：%s" % ", ".join(bad),
                            "改用资源名 + HTTP 方法表达语义，如 POST /device 而非 /device/add"))
        elif mode == "anonymous":
            if "visitor" in segs:
                out.append((ln, raw, "匿名路由仍使用 visitor", "版本号后统一使用 anonymous"))
        elif mode == "pathvar":
            bad = [s for s in segs if re.fullmatch(r"(?:\{[A-Za-z_]\w*(?::[^}]+)?\}|:[A-Za-z_]\w*(?:\([^)]*\))?|<[A-Za-z_][\w:]*>)", s)]
            if bad:
                out.append((ln, raw,
                            "路径变量传业务参数：%s（无实例标识特例）" % ", ".join(bad),
                            "改为 query 参数，如 /device/detail?id=xxx"))
    return out


CREATE_TABLE_RE = re.compile(r"(?i)create\s+table\s+(?:if\s+not\s+exists\s+)?[\s`\"\[]*(?:[`\"\[]?[\w]+[`\"\]]?\.)?[`\"\[]?([\w]+)[`\"\]]?\s*\(")


def _iter_create_tables(text):
    """返回 (line_no, table_name, columns_blob, blob_start)"""
    for m in CREATE_TABLE_RE.finditer(text):
        start = m.end()
        depth = 1
        i = start
        while i < len(text) and depth > 0:
            ch = text[i]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            i += 1
        yield line_of(text, m.start()), m.group(1), text[start:i - 1], start


COL_DEF_RE = re.compile(r"(?im)^\s*`?([A-Za-z_]\w*)`?\s+([A-Za-z]+(?:\s*\(\s*[\d,\s]+\))?(?:\s+unsigned)?)")


def fn_ddl_table(text, rule):
    mode = rule["check"].get("mode")
    out = []
    for line_no, table, blob, blob_start in _iter_create_tables(text):
        cols = {}
        for cm in COL_DEF_RE.finditer(blob):
            name, ctype = cm.group(1).lower(), " ".join(cm.group(2).lower().split())
            if name.upper() in ("PRIMARY", "UNIQUE", "KEY", "INDEX", "CONSTRAINT", "FOREIGN", "CHECK"):
                continue
            # 正则的 ^\s* 会把前导换行一起吃掉，直接用 cm.start() 会让首字段定位到上一行
            lead = len(cm.group(0)) - len(cm.group(0).lstrip())
            cols[name] = (ctype, line_of(text, blob_start + cm.start() + lead))

        if mode == "table_prefix":
            if not re.fullmatch(r"[a-z][a-z0-9]*_[a-z][a-z0-9_]*", table):
                out.append((line_no, table, "业务表缺少统一业务前缀", "按项目业务前缀登记表命名，如 account_user；前缀归属和合库唯一性须人工核对"))
        elif mode == "required_columns":
            missing = [c for c in REQUIRED_COLUMNS if c not in cols]
            if missing:
                out.append((line_no, "CREATE TABLE %s" % table,
                            "表 %s 缺少必备字段：%s" % (table, ", ".join(missing)),
                            "补齐 id(binary(16)) / create_time(bigint) / update_time(bigint)"))

        elif mode == "bool_prefix":
            for name, (ctype, ln) in cols.items():
                if not ctype.startswith("tinyint") and not ctype.startswith("bit"):
                    continue
                if name.startswith("is_"):
                    continue
                if name in BOOL_CANDIDATE_WORDS:
                    out.append((ln, "`%s` %s" % (name, ctype),
                                "布尔字段 %s 缺少 is_ 前缀（表 %s）" % (name, table),
                                "改为 `is_%s` tinyint unsigned" % name))

        elif mode == "pk_type":
            if "id" in cols:
                ctype, ln = cols["id"]
                if not any(ctype.startswith(a) for a in PK_ALLOWED_TYPES):
                    out.append((ln, "`id` %s" % ctype,
                                "表 %s 主键类型是 %s，规范要求 binary(16)" % (table, ctype),
                                "改为 `id` binary(16)，应用层生成 UUIDv7"))
    return out


DML_RE = re.compile(r"(?is)\b(update|delete)\b")


def fn_dml_no_where(text, rule):
    # 屏蔽注释和字符串内容，保持偏移；注释或字面量中的 WHERE 不是保护条件。
    masked = re.sub(r"(?s)/\*.*?\*/|--[^\n]*|\#[^\n]*|'(?:''|\\.|[^'\\])*'|\"(?:\"\"|\\.|[^\"\\])*\"",
                    lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)
    out = []
    for stmt_m in re.finditer(r"(?s)(?:^|;)([^;]+)", masked):
        stmt = stmt_m.group(1)
        head = stmt.strip()
        if not head:
            continue
        if not re.match(r"(?i)(update|delete)\b", head):
            continue
        if re.search(r"(?i)\bwhere\b", head):
            continue
        ln = line_of(text, stmt_m.start(1) + (len(stmt) - len(stmt.lstrip())))
        out.append((ln, head.splitlines()[0][:120],
                    "UPDATE/DELETE 没有 WHERE 条件",
                    "补 WHERE；数据订正先 select 确认范围"))
    return out


# ---------------------------------------------------------------- yml 中间件配置

# 中间件配置块里这些键的值必须是 ${VAR:默认值} 形式。
# 归一化：小写 + 去连字符/下划线，driver-class-name 与 driverClassName 同形。
YML_CONN_KEYS = {
    "host", "port", "username", "password", "url", "jdbcurl",
    "endpoint", "accesskey", "secretkey", "filehost", "driverclassname",
}
# url 类只要求值里出现 ${}——JDBC 串的占位符在中间，不在开头
# （jdbc:dm://dmconn?dmconn=(${DB_ENDPOINT:dm:5236}) 是合规写法）
YML_URL_KEYS = {"url", "jdbcurl"}
# 路径段里出现这些词，认定为中间件配置块（含 JetCache 这类散落节点）
YML_MIDDLEWARE_MARKS = ("datasource", "redis", "rabbitmq", "minio",
                        "jetcache", "tdengine")
# spring.datasource 下这些键是框架标准配置，不是数据源名
YML_DS_STD_KEYS = {
    "url", "username", "password", "driverclassname", "type", "schema",
    "jdbcurl", "hikari", "initializationmode", "platform", "xa",
    "continueonerror", "separator", "sqlscriptencoding", "data", "name",
}
YML_DS_NAME_RE = re.compile(r"^(?:pg|dm|mysql|mariadb|sqlserver|oracle|mongo)_[a-z][a-z0-9_]*$")
YML_DS_INSTANCES = {"tdengine"}

YML_KEY_RE = re.compile(r"^(\s*)(?!-\s)([\w.\-]+)\s*:(.*)$")


def _norm_key(k):
    return re.sub(r"[-_]", "", k.lower())


def _yml_value(raw):
    """冒号后的值：去行尾注释、去成对引号。空值（null）与块标量返回 ''。"""
    v = raw.strip()
    if not v or v[0] in "#|>":
        return ""
    quote = None
    for i, ch in enumerate(v):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and v[i - 1] in " \t":
            v = v[:i]
            break
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        v = v[1:-1]
    return v.strip()


def _yml_keys(text):
    """遍历 yml 键，产出 (行号, 路径段列表, 原始值, 键名)。

    按缩进维护路径栈；键里的点号按路径段展开，
    spring.datasource.pg_device.password 与嵌套写法等价。
    列表项（- 开头）、文档分隔符直接跳过。
    """
    stack = []
    for ln, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip()[0] in "#-%":
            continue
        m = YML_KEY_RE.match(line)
        if not m:
            continue
        indent = len(m.group(1).replace("\t", "    "))
        key = m.group(2)
        while stack and indent <= stack[-1][0]:
            stack.pop()
        path = [s for _, k in stack for s in k.split(".")] + key.split(".")
        stack.append((indent, key))
        yield ln, path, m.group(3), key


def fn_yml_middleware(text, rule):
    """yml 中间件配置检查。mode: literal（连接信息字面量）/ ds_name（数据源命名）"""
    mode = rule["check"].get("mode")
    out = []
    for ln, path, raw, key in _yml_keys(text):
        leaf = _norm_key(path[-1])
        if mode == "literal":
            if leaf not in YML_CONN_KEYS:
                continue
            parent = ".".join(_norm_key(s) for s in path[:-1])
            if not any(mark in parent for mark in YML_MIDDLEWARE_MARKS):
                continue
            val = _yml_value(raw)
            if not val:
                continue
            if leaf in YML_URL_KEYS:
                ok = "${" in val
                why = "URL 未使用 ${环境变量:默认值} 占位符"
            else:
                ok = val.startswith("${")
                why = "连接信息写死了字面量，未走环境变量"
            if not ok:
                out.append((ln, "%s: %s" % (key, val),
                            "%s（%s）" % (why, ".".join(path)),
                            "改为 ${环境变量名:默认值}，变量名见 references/config-middleware.md"))
        elif mode == "ds_name":
            if path[:-1] != ["spring", "datasource"]:
                continue
            if leaf in {_norm_key(k) for k in YML_DS_STD_KEYS}:
                continue
            if key in YML_DS_INSTANCES or YML_DS_NAME_RE.match(key):
                continue
            out.append((ln, key,
                        "数据源名 %s 不符合「类型前缀_库名」（如 pg_device）" % key,
                        "改为 pg_/dm_/mysql_ 等类型前缀_库名；确有其它前缀请在行尾加 dev-standards:ignore 并记入 decisions.md"))
    return out


CUSTOM_FN = {
    "api_path": fn_api_path,
    "ddl_table": fn_ddl_table,
    "dml_no_where": fn_dml_no_where,
    "yml_middleware": fn_yml_middleware,
}


# ---------------------------------------------------------------- 执行

def run_regex(text, lines, rule):
    check = rule["check"]
    flags = 0
    for f in str(check.get("flags", "")).split("|"):
        f = f.strip().upper()
        if f:
            flags |= getattr(re, f, 0)
    out = []
    try:
        rx = re.compile(check["pattern"], flags)
    except re.error as e:
        raise InfrastructureError("INVALID_REGEX", "正则无效：%s" % e, rule=rule["id"])
    for m in rx.finditer(text):
        ln = line_of(text, m.start())
        if is_ignored(lines, ln):
            continue
        raw = m.group(0).strip()[:160]
        out.append((ln, raw, check.get("message", rule["desc"]), check.get("suggest", "")))
    return out


def run_custom(text, lines, rule):
    check = rule["check"]
    fn = CUSTOM_FN.get(check.get("fn"))
    if fn is None:
        raise InfrastructureError("UNKNOWN_CHECKER", "未知检查器：%s" % check.get("fn"),
                                  rule=rule["id"])
    out = []
    for ln, raw, msg, suggest in fn(text, rule):
        if is_ignored(lines, ln):
            continue
        out.append((ln, raw.strip()[:160], msg, suggest))
    return out


def is_excluded(path, rule):
    """按规则配置匹配路径豁免。"""
    pats = rule["check"].get("exclude") or []
    if not pats:
        return False
    p = str(path).replace("\\", "/")
    return any(fnmatch.fnmatch(p, pat) or fnmatch.fnmatch(path.name, pat) for pat in pats)


def check_file(path, rules_by_type):
    try:
        text = read_text(path)
    except (OSError, UnicodeError) as e:
        raise InfrastructureError("FILE_READ_FAILED", "读取失败：%s" % e, path)
    lines = text.splitlines()
    ftypes = classify(path)
    hits = []
    seen = set()
    for rule in rules_by_type:
        if not applies(rule["types"], ftypes):
            continue
        if is_excluded(path, rule):
            continue
        kind = rule["check"].get("kind")
        try:
            results = run_regex(text, lines, rule) if kind == "regex" else run_custom(text, lines, rule)
        except InfrastructureError as e:
            if not e.detail["file"]:
                e.detail["file"] = str(path)
            if not e.detail["rule"]:
                e.detail["rule"] = rule["id"]
            raise
        except Exception as e:
            raise InfrastructureError("CHECKER_FAILED", "检查器执行失败：%s" % e,
                                      path, rule["id"])
        for ln, raw, msg, suggest in results:
            key = (rule["id"], ln)
            if key in seen:
                continue
            seen.add(key)
            hits.append({
                "rule": rule["id"],
                "level": rule.get("level", "error"),
                "file": str(path),
                "line": ln,
                "text": raw,
                "message": msg,
                "suggest": suggest,
                "doc": rule.get("doc", ""),
            })
    return hits


def validate_rules(cfg):
    if not isinstance(cfg, dict) or not isinstance(cfg.get("rules"), list) or not cfg["rules"]:
        raise InfrastructureError("INVALID_RULES", "规则表必须包含非空 rules 数组")
    seen = set()
    for rule in cfg["rules"]:
        if not isinstance(rule, dict):
            raise InfrastructureError("INVALID_RULES", "规则必须是对象")
        rid = rule.get("id")
        check = rule.get("check")
        if (not isinstance(rid, str) or not rid or rid in seen
                or rule.get("level") not in ("error", "info")
                or not isinstance(rule.get("types"), list) or not rule["types"]
                or not all(isinstance(t, str) for t in rule["types"])
                or not isinstance(rule.get("desc"), str) or not isinstance(check, dict)):
            raise InfrastructureError("INVALID_RULES", "规则字段非法或 id 重复", rule=str(rid))
        seen.add(rid)
        if check.get("exclude") is not None and (
                not isinstance(check["exclude"], list)
                or not all(isinstance(p, str) for p in check["exclude"])):
            raise InfrastructureError("INVALID_RULES", "exclude 必须是字符串数组", rule=rid)
        kind = check.get("kind")
        if kind == "custom":
            if not isinstance(check.get("fn"), str) or check["fn"] not in CUSTOM_FN:
                raise InfrastructureError("UNKNOWN_CHECKER", "未知检查器：%s" % check.get("fn"), rule=rid)
            modes = {
                "api_path": {"camel", "underscore", "predicate", "pathvar", "anonymous"},
                "ddl_table": {"required_columns", "bool_prefix", "pk_type", "table_prefix"},
                "yml_middleware": {"literal", "ds_name"},
            }
            if check["fn"] in modes and (not isinstance(check.get("mode"), str)
                                             or check["mode"] not in modes[check["fn"]]):
                raise InfrastructureError("INVALID_RULES", "检查器 mode 非法", rule=rid)
        elif kind == "regex":
            if not isinstance(check.get("pattern"), str):
                raise InfrastructureError("INVALID_RULES", "正则 pattern 必须是字符串", rule=rid)
            flags = 0
            for flag in str(check.get("flags", "")).split("|"):
                flag = flag.strip().upper()
                if flag:
                    value = getattr(re, flag, None)
                    if not isinstance(value, int):
                        raise InfrastructureError("INVALID_RULES", "未知正则标志：%s" % flag, rule=rid)
                    flags |= value
            try:
                re.compile(check["pattern"], flags)
            except (re.error, ValueError, OverflowError) as e:
                raise InfrastructureError("INVALID_REGEX", "正则无效：%s" % e, rule=rid)
        else:
            raise InfrastructureError("INVALID_RULES", "未知检查类型：%s" % kind, rule=rid)
    return cfg["rules"]


def report_infrastructure(args, errors, files=0, rules=0):
    if args.json:
        print(json.dumps({
            "version": VERSION, "scanned": {"files": files, "rules": rules},
            "summary": {"error": 0, "info": 0}, "passed": False, "partial": True,
            "violations": [], "infrastructure_errors": errors,
        }, ensure_ascii=False, indent=2))
    for error in errors:
        print("基础设施错误 [%s] %s %s %s" % (
            error["code"], error["file"], error["rule"], error["message"]), file=sys.stderr)
    return 2


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="dev-standards 规范门禁检查")
    ap.add_argument("paths", nargs="*", help="要检查的文件或目录")
    ap.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    ap.add_argument("--min-level", default="info", choices=["info", "error"], help="只输出不低于该级别的问题")
    ap.add_argument("--rules", default=str(RULES_PATH), help="规则表路径")
    ap.add_argument("--where", action="store_true", help="打印脚本与规则表路径后退出")
    ap.add_argument("--include-skill", action="store_true", help="连本 Skill 自身目录一起扫描（默认跳过）")
    args = ap.parse_args()

    if args.where:
        # 统一成正斜杠：和写进项目规则文件里的路径字符串保持一致，方便直接复制
        print("skill_dir: %s" % SKILL_DIR.as_posix())
        print("scripts:   %s" % HERE.as_posix())
        print("rules:     %s" % Path(args.rules).as_posix())
        print("version:   %s" % VERSION)
        return 0

    if not args.paths:
        ap.error("至少给一个要检查的路径（或用 --where 查看脚本位置）")

    missing = [t for t in args.paths if not Path(t).exists()]
    if missing:
        return report_infrastructure(args, [
            InfrastructureError("PATH_UNAVAILABLE", "路径不存在，不能当成通过", t).detail
            for t in missing])

    try:
        cfg = json.loads(Path(args.rules).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError) as e:
        return report_infrastructure(args, [InfrastructureError(
            "RULES_READ_FAILED", "规则表读取失败：%s" % e, args.rules).detail])
    try:
        rules = validate_rules(cfg)
        files = [p for p in iter_files(args.paths, args.include_skill) if classify(p)]
    except InfrastructureError as e:
        return report_infrastructure(args, [e.detail])
    except OSError as e:
        return report_infrastructure(args, [InfrastructureError(
            "SCAN_FAILED", "路径扫描失败：%s" % e, getattr(e, "filename", "")).detail])
    if not files:
        return report_infrastructure(args, [InfrastructureError(
            "NO_APPLICABLE_FILES", "未发现适用文件，不能作为检查通过").detail], 0, len(rules))
    violations = []
    errors = []
    for f in files:
        try:
            violations.extend(check_file(f, rules))
        except InfrastructureError as e:
            errors.append(e.detail)
    if errors:
        return report_infrastructure(args, errors, len(files), len(rules))

    if args.min_level == "error":
        violations = [v for v in violations if v["level"] == "error"]

    violations.sort(key=lambda v: (v["level"] != "error", v["file"], v["line"], v["rule"]))
    n_err = sum(1 for v in violations if v["level"] == "error")
    n_info = sum(1 for v in violations if v["level"] == "info")

    if args.json:
        print(json.dumps({
            "version": VERSION,
            "scanned": {"files": len(files), "rules": len(rules)},
            "summary": {"error": n_err, "info": n_info},
            "passed": n_err == 0,
            "violations": violations,
            "infrastructure_errors": [],
        }, ensure_ascii=False, indent=2))
    else:
        print("dev-standards 规范检查 v%s" % VERSION)
        print("扫描 %d 个文件 / %d 条规则" % (len(files), len(rules)))
        print("")
        if not violations:
            print("通过：未发现问题。")
        for v in violations:
            tag = "error" if v["level"] == "error" else " info"
            print("[%s] %-6s %s:%d" % (tag, v["rule"], v["file"], v["line"]))
            print("        原文  %s" % v["text"])
            print("        问题  %s" % v["message"])
            if v["suggest"]:
                print("        改法  %s" % v["suggest"])
            if v["doc"]:
                print("        依据  %s" % v["doc"])
            print("")
        print("-" * 60)
        if n_err:
            print("未通过：error %d 个，info %d 个。修完或记录豁免理由前，不要声称已完成。" % (n_err, n_info))
        else:
            print("通过：error 0 个，info %d 个（info 不阻断）。" % n_info)

    return 1 if n_err else 0


if __name__ == "__main__":
    sys.exit(main())
