#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按功能只读观察环境；不安装、不联网、不启动外部程序、不读取凭据。"""

import argparse
import json
import os
import sys

sys.dont_write_bytecode = True

from path_safety import project_root

CAPABILITIES = ("规范检索与静态检查", "项目文件写入与恢复")
STATUSES = ("ready", "partial", "needs_setup", "unavailable")


def inspect_environment(root, capability=CAPABILITIES[0]):
    if capability not in CAPABILITIES:
        raise ValueError("未知功能：%s" % capability)
    root = project_root(root)
    items, limitations, recovery = [], [], []
    status = "ready"
    python_ok = sys.version_info >= (3, 7)
    items.append({"id": "python-version", "ok": python_ok,
                  "detail": ".".join(str(n) for n in sys.version_info[:3]), "evidence_label": "已验证"})
    if not python_ok:
        status = "unavailable"
        recovery.append("由用户准备Python 3.7+；不自动安装")
    modes = os.R_OK | os.X_OK
    if capability == "项目文件写入与恢复":
        modes |= os.W_OK
    accessible = os.access(str(root), modes)
    items.append({"id": "workspace-access", "ok": accessible,
                  "detail": "只读权限提示，不试写，不证明实际访问成功或已获授权", "evidence_label": "部分验证"})
    if not accessible and status != "unavailable":
        status = "needs_setup"
        recovery.append("由用户确认普通工作区和所需读写权限，不提权或修改外部配置")
    if capability == "规范检索与静态检查":
        limitations.append("不检查写权限；环境就绪不代表门禁覆盖规则通过")
    else:
        if status == "ready":
            status = "partial"
        limitations.append("权限观察不能证明真实写入成功；未验证具体目标、快照完整性或并发目录稳定性")
        recovery.append("确认具体目标与命令，排除并发目录置换，写前重新检查路径边界")
    limitations.append("此结果不授予执行权限，不代表回归或业务验收通过")
    return {"schema_version": "1", "status": status, "capability": capability,
            "limitations": limitations, "recovery": recovery, "read_only": True,
            "execution_authorized": False, "network_accessed": False, "credentials_read": False,
            "checks": items, "note": "ready仅表示本功能的可观察环境要求就绪，不表示工具执行或业务规则已验证"}


def main():
    parser = argparse.ArgumentParser(description="按功能只读环境检查，不安装、不运行外部命令")
    parser.add_argument("--root", default=".", help="已确认项目或维护工作区根")
    parser.add_argument("--capability", choices=CAPABILITIES, default=CAPABILITIES[0], help="仅观察所选功能所需环境")
    parser.add_argument("--json", action="store_true", help="输出JSON（默认也是JSON）")
    args = parser.parse_args()
    try:
        result = inspect_environment(args.root, args.capability)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "unavailable", "capability": args.capability,
                          "limitations": [str(exc)], "recovery": ["确认普通工作区根与读取权限"],
                          "execution_authorized": False}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] in ("ready", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
