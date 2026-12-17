# 检查、备份与项目接入

**适用范围**：执行检查、快搜、备份、恢复、契约记录、生成项目规则或维护本 Skill 时加载。普通规范阅读不需要解释器、账号或凭据。

## 1. 执行前提

- 将 <skill> 替换为当前 SKILL.md 所在目录的绝对路径，项目参数使用已确认项目根；不要假定当前工作目录就是 Skill 目录。
- 脚本要求 Python 3.7+、标准库，无需 pip。使用实际存在且版本合适的 python 或 python3。
- 先完成适用静态预检、能力审查、具体命令及隔离确认；预检 blocked、扫描不完整或无法满足隔离条件时停止执行，改用原生文件工具人工比对，标明未运行门禁。
- 不移动 rules.json、不修改外部检查器、不用风险确认参数规避阻断。安装、网络、提权、外部配置修改不能作为默认恢复操作。
- 环境观察不等于写入权限验证或执行授权；清单缺失时报告依赖描述不完整，不重建或假定通过。
- 仅在确认工作区及文件范围内写入；维护 Skill 不自动触发业务项目 backup.py 或 contract.py 写入。修改 Skill 前保存原件，安装和发布另行授权。

## 手动检查更新

- 从技能目录之外执行 `python -B "<skill>/scripts/update.py"`；只查询时追加 `--check-only`。仅在用户明确要求检查本技能更新时联网。需要 Python 3.7+、可访问 GitHub 的 HTTPS 网络，不需要 Git、账号或密钥。
- 固定来源为 `LeonKou/Skills` 的 `main`，以 `skills/dev-standards/SKILL.md` 顶部唯一的 `version: X.Y.Z` 为准。先锁定远端提交，再从同一提交比较与下载。同版本不下载、不写入；不同版本按要求同步远端，包括远端版本号低于本地的情况；提交变化但版本号相同不触发更新。
- 仅替换脚本所在的手动安装目录，不接收任意目标路径。开发仓库中的源码、市场托管包不得自更新。实际替换前检查安装路径、归档与版本，保留完整旧目录作为同级隐藏备份；不要自动清理备份。不执行下载来的代码。更新后开启新会话重新加载。
- 结果 JSON 中 `current` 为一致，`different` 为仅查询且有差异，`updated` 为更新成功，`error` 为失败（退出 2）。更新失败优先保留或恢复原目录；若自动恢复失败，按错误报告的备份路径手动处理。预检不通过、网络受限或目录不允许替换时停止，不绕过。

## 2. 规范定位

```text
python "<skill>/scripts/search.py" "HTTP" --json
python "<skill>/scripts/search.py" "T1" --context 2
python "<skill>/scripts/search.py" "分页" --limit 10
```

固定搜索 SKILL.md 与 references 一级 Markdown；多词按同行 AND 匹配。输出相对路径、行号、章节、有限上下文，不执行命中内容。退出码 0 为命中，1 为无命中，2 为读取或参数失败。无命中先换同义词并读领域正文，不能推断不存在约束。无法执行时使用原生内容搜索，搜索摘要不能替代正文。

## 3. 单文件合规门禁

```text
python "<skill>/scripts/check.py" <改动路径>
```

- 退出 0：仅表示自动覆盖范围内无 error，不代表全部规范或业务验收。
- 退出 1：存在 error，修复或报告阻断；行级豁免必须具体说明并记录。
- 退出 2：参数或基础设施失败，不能当作零违规；使用 --json 查看 infrastructure_errors。
- info 仅提示，不升级为 error。scripts/rules.json 是规则配置；新增 custom 检查器仍需实现代码，不能仅写 JSON 即声称支持。
- --where 定位规则来源与版本；--json 输出机器可读结果。默认跳过 Skill 自身，--include-skill 纳入自身；故意违规测试夹具不能充当业务示例。

## 4. 跨端检查与基线

```text
python "<skill>/scripts/contract.py" check --root <项目根>
python "<skill>/scripts/contract.py" log --root <项目根> --slug <简短描述> --apply
```

- 只硬比较前端 URL ↔ 后端路由、实体字段 ↔ 表字段；不把响应 DTO 与实体强行逐字段比较。
- 路由、表列、实体字段或前端调用的增删改属于契约变更；仅样式、注释或方法内部实现不属于。
- check 退出 1 表示不一致或缺少变化记录；退出 0 也须核对实际抽取范围与提示，零抽取不是充分验证。
- 记录骨架由 log 生成，人工补充原因、各端状态与遗留事项；禁止手写或篡改 contract-state 指纹。
- log --apply 推进基线，只在一批修改完成后运行。slug 限 1—64 字符中文、英文、数字、连字符或下划线，不含路径。
- .dev-standards/contract.json 与 .dev-standards/changes/ 随业务仓库提交；脚本不能替业务决定修改哪一端。

## 5. 备份、恢复与边界

```text
python "<skill>/scripts/backup.py" --root <项目根> save <文件>
python "<skill>/scripts/backup.py" --root <项目根> restore <文件>
python "<skill>/scripts/backup.py" --root <项目根> restore --all
```

恢复默认预演，确认具体恢复清单后才加 --yes。备份位于项目 .dev-standards/backup，加入业务仓库忽略规则。写入需拒绝项目外、规则来源、链接或 Windows reparse 路径及非普通文件目标；恢复前检查路径、大小和 SHA256。排除并发目录替换，不承诺抵御恶意竞态或多文件全量事务；失败后逐项核查，不报告整体成功。

## 6. 项目规则接入

```text
python "<skill>/scripts/init_rules.py" --root <项目根> --target all --dry-run
python "<skill>/scripts/init_rules.py" --root <项目根> --target all --apply
```

先预演，再确认写入。项目规则模板为 AGENTS.md；跨平台安装位置、target、已有文件合并行为见包内 README.md。采用当前 Skill 安装路径：全局安装生成绝对引用，项目内安装可用相对引用，--path-style rel|abs 可显式选择。不要把支持自定义路径理解为安装授权，不覆盖用户无关内容。

## 7. 维护与回归

- 修改规范前读取对应领域正文及决策依据；当前规则优先，历史记录不恢复已撤销的前端要求。未覆盖场景明确标注推导，必要时询问，不擅自变为硬规则。
- 修改门禁或规则后，在预检、命令授权和隔离均满足时运行 tests/run.py；变异检查 tests/mutation.py 另行确认，不因文件存在宣称通过。
- tests/fixtures 是故意合规或违规的只读样例；写入测试使用独立临时副本，不能改变源夹具。
- 新检查补充精确正反例，分别检查误报与漏报；入口调整检查引用存在性、条件路由和正反触发，不把静态路由演练当成模型触发率实测。
- 输出修改范围、验证命令与结果、未验证项和阻断。不得继承历史测试通过结论。
