# 项目开发规范

本段由 `dev-standards` 提供，由 `scripts/init_rules.py --apply` 写入。下面的路径已按本 Skill 的实际安装位置替换完毕：全局安装是绝对路径，项目内安装是相对项目根的路径。

基础目录：`{SKILL_DIR}`

## 这个项目的技术规范不是可选项

写接口、建表、处理配置与时间金额契约之前先读对应规范；写完在声称完成之前跑一次检查。规范细则不在本文件里，在
`{SKILL_DIR}/references/` 下，按下面的时机读取，**不要一次全读，也不要凭记忆写**。

## 什么时机读哪个文件

| 时机（正在做的事） | 读这个 |
|---|---|
| 新增或修改一个 HTTP 接口、决定 URL 长什么样、选 GET/POST/PUT/PATCH/DELETE | `{SKILL_DIR}/references/api-routing.md` |
| 决定接口返回什么结构、错误怎么返回、分页字段叫什么 | `{SKILL_DIR}/references/api-response.md` |
| 建表、加字段、改字段类型、给表或字段起名 | `{SKILL_DIR}/references/database-schema.md` |
| 加索引、写查询、写分页、写 update/delete | `{SKILL_DIR}/references/database-index-sql.md` |
| 配中间件连接信息、写数据源、定环境变量名、查配置有没有写死地址密码 | `{SKILL_DIR}/references/config-middleware.md` |
| 处理时间单位、时区、金额存储/运算/舍入与币种 | `{SKILL_DIR}/references/time-money.md` |
| 设计或修改母版页、iframe内容页、全局样式/交互配置、通信机制或RTL | `{SKILL_DIR}/references/frontend-presentation.md` |
| 改完多个端，要确认前端请求与后端路由、实体字段与表结构是否对得上 | `{SKILL_DIR}/references/contract.md` |
| 在写 Java / Spring Boot | 追加 `{SKILL_DIR}/references/lang-java.md` |
| 在写 Go | 追加 `{SKILL_DIR}/references/lang-go.md` |
| 在写 Node.js | 追加 `{SKILL_DIR}/references/lang-node.md` |
| 在写 Python | 追加 `{SKILL_DIR}/references/lang-python.md` |

语言文件只在确认了语言之后加载，且一次只加载当前在改的那一种。

用户明确要求检查 dev-standards 更新时，按 `{SKILL_DIR}/references/execution.md` 的手动更新小节处理；与普通开发门禁分开，不后台联网。

## 交付前必须跑

前端按 `{SKILL_DIR}/references/frontend-presentation.md` 的 F1–F7 执行：保留页面级 html/js/css/dependency/images 归属；统一产品页面前缀、母版＋同源 iframe 及通信 SDK；集中管理语言、主题、动效、字体、交互资源包。语言采用 URL locale > 产品路径 Cookie locale > Accept-Language > 项目默认值。时间遵循 time-money.md。新建前端按 F1 选择编译或免编译方案，不指定具体 UI；资源包同步须验证 SDK 能力，不把最小随包实现当作完整实现。前端 URL 契约检查继续保留。

**第一道门：单文件合规**（路由写法、DDL 类型、字段命名、中间件连接配置等）

```bash
python "{SKILL_DIR}/scripts/check.py" <改动路径>
```

**第二道门：跨端契约对齐**（前端调的 URL 后端有没有、实体字段表里有没有）

```bash
python "{SKILL_DIR}/scripts/contract.py" check --root <项目根>
```

执行前读取 `{SKILL_DIR}/references/execution.md`，满足预检、授权与隔离条件。退出 1 表示规则违规，退出 2 表示基础设施失败；不能用豁免理由绕过基础设施失败。零适用文件或零抽取不能作为通过。维护 Skill 不自动向业务项目写入基线。

门禁扫全量代码，**不区分新旧**：规范更新后对已有代码同样生效，没有"存量豁免""分目录白名单""以后再迁"这类口子。`dev-standards:ignore` 只用于门禁确实判不了的单点场景，必须写明原因，它不是存量豁免通道。

### 契约变了必须留记录

改了路由、表结构、实体字段、前端调用，`contract.py check` 会判定"契约已变更"。这时必须有一份记录封存当前状态，否则阻断：

```bash
python "{SKILL_DIR}/scripts/contract.py" log --root <项目根> --slug <简短描述> --apply
```

记录骨架由脚本从 diff 生成，**不要手写，也不要改记录头部 `contract-state` 指纹**。你只需要补三样：为什么改、四端跟进状态、遗留到下次。

`log --apply` 会同时推进基线，所以必须在一批改动完成之后再跑，不要改到一半封存。

`.dev-standards/contract.json` 与 `.dev-standards/changes/` 都要提交进仓库，否则跨会话 diff 失效。

- 改前留快照：`python "{SKILL_DIR}/scripts/backup.py" --root <项目根> save <文件>`
- 回到改前：`python "{SKILL_DIR}/scripts/backup.py" --root <项目根> restore <文件>` 或 `restore --all`

## 规范决策记录

两类决定要分开记，不要混在一起：

**规范本身的取舍**（"为什么响应不包装""为什么主键是 UUIDv7"这类）已经写在
`{SKILL_DIR}/references/decisions.md` 里，含被否的方案和代价。**要改某条规范之前先读它**，
确认当初的前提是否还成立；推翻则在那里追加一条「替代 D-x」，不要直接改条文了事。

**本项目的取舍**（规范没覆盖的场景、本次破例、临时例外）记在这一节，追加一行，不要新建文件：

```
YYYY-MM-DD | 决定 | 原因 | 影响范围
```

已记录：

（暂无）
