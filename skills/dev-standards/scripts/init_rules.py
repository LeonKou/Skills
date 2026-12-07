#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按平台原生约定生成项目级规则文件。

不发明文件名，只用各平台已存在的约定：
    AGENTS.md                        跨平台通用标准（Codex / Cursor / Copilot / Jules / Zed / Warp / opencode / Amp ...）
    CLAUDE.md                        Claude Code 原生（用 @AGENTS.md 导入，避免两份内容）
    .cursor/rules/*.mdc              Cursor 原生（frontmatter: globs）
    .github/copilot-instructions.md  GitHub Copilot 原生
    GEMINI.md                        Gemini CLI 原生
    .codebuddy/rules/*.mdc           WorkBuddy / CodeBuddy 原生（frontmatter: paths）

两种安装位置都会自动适配：
    全局安装（~/.claude/skills/dev-standards）  -> 规则文件里写绝对路径
    项目内安装（<项目>/.claude/skills/dev-standards） -> 规则文件里写相对项目根的路径，团队共享可移植

默认只预演，不写文件；确认后加 --apply。

用法：
    python init_rules.py                          # 预演，目标 AGENTS.md
    python init_rules.py --target all             # 预演全部平台
    python init_rules.py --target all --dry-run   # 同预演，显式写法
    python init_rules.py --target all --apply     # 实际写入
    python init_rules.py --target all --apply --path-style rel
"""

import argparse
import sys
from pathlib import Path

from path_safety import atomic_write, checked_path, project_root

SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATE = SKILL_DIR / "AGENTS.md"

BEGIN = "<!-- dev-standards:begin -->"
END = "<!-- dev-standards:end -->"

GLOBS = [
    "**/*.java", "**/*.go", "**/*.js", "**/*.mjs", "**/*.cjs",
    "**/*.jsx", "**/*.ts", "**/*.tsx", "**/*.py", "**/*.sql",
    "**/*.yml", "**/*.yaml", "**/*.html", "**/*.htm",
]

TARGETS = ("agents", "claude", "cursor", "copilot", "gemini", "workbuddy")

# 平台 -> frontmatter 里表示「作用于哪些文件」的字段名
GLOB_KEY = {"cursor": "globs", "workbuddy": "paths"}


def out(msg=""):
    print(msg)


def detect_scope(root):
    """skill 是否装在项目目录内。"""
    try:
        SKILL_DIR.relative_to(root)
        return "project"
    except ValueError:
        return "global"


def skill_ref(root, style):
    """写进规则文件的 skill 路径。auto: 项目内用相对路径，全局用绝对路径。"""
    abs_ref = str(SKILL_DIR).replace("\\", "/")
    if style == "abs":
        return abs_ref
    if style == "auto":
        style = "rel" if detect_scope(root) == "project" else "abs"
    try:
        rel = SKILL_DIR.relative_to(root)
    except ValueError:
        return abs_ref
    s = str(rel).replace("\\", "/")
    return "./" + s if s and s != "." else "."


def load_body(root, style):
    if not TEMPLATE.is_file():
        raise SystemExit("找不到模板 %s" % TEMPLATE)
    raw = TEMPLATE.read_text(encoding="utf-8")
    return raw.replace("{SKILL_DIR}", skill_ref(root, style)).strip()


def wrap_block(body):
    return "%s\n%s\n%s" % (BEGIN, body, END)


def merge(existing, body):
    """幂等合并：有标记区就替换，没有就追加。"""
    block = wrap_block(body)
    if BEGIN in existing and END in existing:
        head = existing.split(BEGIN)[0]
        tail = existing.split(END, 1)[1]
        return head + block + tail, "replace"
    if not existing:
        return block + "\n", "append"
    base = existing if existing.endswith("\n") else existing + "\n"
    return base + "\n" + block + "\n", "append"


def mdc(body, target, always_apply=False):
    globs = ", ".join('"%s"' % g for g in GLOBS)
    key = GLOB_KEY.get(target, "globs")
    fm = ("---\n"
          "description: 团队开发规范约束（接口 / 数据库 / 中间件），写代码前按此路由读规范，交付前跑检查\n"
          "%s: [%s]\n"
          "alwaysApply: %s\n"
          "---\n\n") % (key, globs, "true" if always_apply else "false")
    return fm + wrap_block(body) + "\n"


def plan(root, targets, body):
    """返回 [(路径, 内容, 模式)]，模式：agents / claude-import / mdc / mdc:<target>"""
    jobs = []
    if "claude" in targets and "agents" not in targets:
        jobs.append((root / "AGENTS.md", body, "agents"))
    for t in targets:
        if t == "agents":
            jobs.append((root / "AGENTS.md", body, "agents"))
        elif t == "claude":
            jobs.append((root / "CLAUDE.md", "@AGENTS.md\n", "claude-import"))
        elif t == "cursor":
            jobs.append((root / ".cursor" / "rules" / "dev-standards.mdc",
                         mdc(body, "cursor"), "mdc:cursor"))
        elif t == "copilot":
            jobs.append((root / ".github" / "copilot-instructions.md", body, "agents"))
        elif t == "gemini":
            jobs.append((root / "GEMINI.md", body, "agents"))
        elif t == "workbuddy":
            jobs.append((root / ".codebuddy" / "rules" / "dev-standards.mdc",
                         mdc(body, "workbuddy"), "mdc:workbuddy"))
    return jobs


def describe(path, mode, content):
    exists = path.exists()
    if mode == "claude-import":
        if exists:
            old = path.read_text(encoding="utf-8", errors="replace")
            if "@AGENTS.md" in old:
                return "已有 @AGENTS.md 导入，无需改动", None
            return "追加一行 @AGENTS.md 导入", old.rstrip("\n") + "\n@AGENTS.md\n"
        return "新建（一行导入，内容全部在 AGENTS.md）", content
    if not exists:
        # mdc 的 content 已带 frontmatter + 标记区，不能再包一层
        return "新建", (content if mode.startswith("mdc") else wrap_block(content))
    old = path.read_text(encoding="utf-8", errors="replace")
    if mode.startswith("mdc"):
        if BEGIN in old:
            return "重写（脚本管理，已有标记区）", content
        return "跳过（已存在且不是本脚本生成，请手工合并）", None
    merged, how = merge(old, content)
    return ("替换标记区" if how == "replace" else "追加标记区（保留原有内容）"), merged


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="生成项目级规范规则文件（默认预演）")
    ap.add_argument("--root", default=".", help="项目根目录，默认当前目录")
    ap.add_argument("--target", default="agents",
                    help="agents|claude|cursor|copilot|gemini|workbuddy|all，可用逗号分隔")
    ap.add_argument("--apply", action="store_true", help="实际写入；不加则只预演")
    ap.add_argument("--dry-run", action="store_true",
                    help="显式预演（与默认行为相同，保留此开关以兼容习惯写法）")
    ap.add_argument("--path-style", default="auto", choices=["auto", "rel", "abs"],
                    help="规则文件里的 skill 路径：auto=项目内用相对、全局用绝对（默认）")
    ap.add_argument("--print", dest="show", action="store_true", help="预演时打印完整内容")
    args = ap.parse_args()

    if args.apply and args.dry_run:
        out("--apply 与 --dry-run 不能同时使用。")
        return 2

    try:
        root = project_root(args.root)
    except (OSError, ValueError) as exc:
        out("根目录无效：%s" % exc)
        return 2

    targets = []
    for t in args.target.split(","):
        t = t.strip().lower()
        if t == "all":
            targets = list(TARGETS)
            break
        if t and t not in TARGETS:
            out("未知 target：%s（可选 %s）" % (t, ", ".join(TARGETS + ("all",))))
            return 2
        if t:
            targets.append(t)

    scope = detect_scope(root)
    ref = skill_ref(root, args.path_style)
    body = load_body(root, args.path_style)
    jobs = plan(root, targets, body)

    out("dev-standards 规则生成")
    out("Skill 目录：%s" % SKILL_DIR.as_posix())
    out("安装位置：%s" % ("项目内（%s）" % scope if scope == "project" else "项目外 / 全局"))
    out("规则内引用：%s" % ref)
    out("项目根目录：%s" % root.as_posix())
    out("模式：%s" % ("写入" if args.apply else "预演（不写文件）"))
    out("")

    warnings = []
    if (root / "CODEBUDDY.md").exists() and "agents" in targets:
        warnings.append("项目已有 CODEBUDDY.md，其优先级高于 AGENTS.md，新生成的 AGENTS.md 可能不会被加载。"
                        "建议把标记区内容并入 CODEBUDDY.md。")
    if "gemini" in targets:
        warnings.append("Gemini CLI 默认读 GEMINI.md；若想让它读 AGENTS.md，需在 settings.json 里把 "
                        "context.fileName 设为包含 AGENTS.md 的列表。")
    if scope == "global" and args.path_style != "rel":
        warnings.append("规则文件里写的是绝对路径，只在本机有效。若规则文件要提交到团队仓库，"
                        "请把 skill 装到项目内后再跑，或显式指定 --path-style rel（前提是 skill 在项目内）。")
    if scope == "global" and args.path_style == "rel":
        warnings.append("--path-style rel 需要 skill 位于项目根之内，当前是全局安装，已回退为绝对路径。")

    prepared = []
    try:
        for path, content, mode in jobs:
            checked_path(root, path, write=True)
            desc, final = describe(path, mode, content)
            prepared.append((path, desc, final))
    except (OSError, ValueError) as exc:
        out("写入边界校验失败：%s" % exc)
        return 2

    written = 0
    for path, desc, final in prepared:
        # 不用 Path.is_relative_to（3.9+），这个包要跑在 3.7 上
        try:
            rel = path.relative_to(root)
        except ValueError:
            rel = path
        out("%-46s %s" % (rel.as_posix() if isinstance(rel, Path) else str(rel), desc))
        if final is None:
            continue
        if args.show and not args.apply:
            out("-" * 60)
            out(final[:4000].rstrip())
            out("-" * 60)
        if args.apply:
            try:
                atomic_write(root, path, final.encode("utf-8"))
            except (OSError, ValueError) as exc:
                out("写入失败：%s" % exc)
                return 2
            written += 1

    out("")
    for w in warnings:
        out("注意：%s" % w)
    if warnings:
        out("")
    if args.apply:
        out("完成：写入 / 更新 %d 个文件。" % written)
        out("下一步：python \"%s/scripts/check.py\" <你要检查的路径>" % ref)
    else:
        out("以上为预演。确认无误后加 --apply 实际写入；想看完整内容加 --print。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
