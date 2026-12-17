# dev-standards

团队开发规范约束。一套文件，多个 AI 编程平台通用。

当前版本 **2.3.0**（`python "<skill>/scripts/check.py" --where` 可查）。

规范细则在 `references/` 下按需加载。这里只讲怎么装、怎么接、怎么用。

## 能力索引与只读定位

SKILL.md 是唯一能力路由，按任务加载 references，再用 scripts 做确定性检查。只读定位入口为 `scripts/search.py`，支持关键词、规则编号、JSON 输出和有限上下文；不会搜索业务目录或执行命中内容。命令和关联必读策略统一维护在 SKILL.md，检索结果不能代替规范正文。快搜结果仅作定位；是否实测以具体执行记录为准。

## 前端初步规范

读取 `references/frontend-presentation.md` 的 F1–F7：保留页面级 html/js/css/dependency/images 资源归属；页面和静态资源统一产品前缀；母版＋同源 iframe 通过统一 SDK 协调。共享目录以 i18n/themes/motions/fonts/interactions 分别管理可选资源包，使用清单、版本、白名单、加载确认和失败回退，不规定具体 UI 或资源数量。语言优先级 URL locale > 产品路径 Cookie locale > Accept-Language > 项目默认值，支持列表由项目声明。新建前端按 F1 二选一：A 为 React + Vite + Tailwind CSS + shadcn/ui；B 为浏览器可直接执行的 HTML / ES Modules + Tailwind CSS + Web Awesome 或 Shoelace + Alpine.js 或 Preact + HTM。B 生产使用预生成静态 CSS，Play CDN 仅供开发。目录树的 `index/html/index.html` 为 B 的源码入口，不强制 A 使用。时间继续按 time-money.md 的毫秒契约执行。

随包 bridge.js 是四语言最小同源协议，不支持资源包选择同步或完整语言协商；项目须扩展协议和测试或采用已验证 SDK，不能将规范落盘当作功能完成。当前检查器不自动验证新增前端契约。

旧前端规范按原相对路径封存到工作区 `.workbuddy/archive/frontend-reset-20261130/dev-standards/`，不参与现行加载。新规范不自动恢复旧历史决策；跨端契约范围继续有效。

## 目录

```text
dev-standards/
├── SKILL.md              Skill 入口（Agent Skills 标准 frontmatter）
├── AGENTS.md             项目级规则入口模板，可合并进项目根 AGENTS.md
├── README.md             本文件
├── skill-dependencies.json  运行环境与功能降级清单
├── references/           按需加载
│   ├── api-routing.md            路由结构 R1-R9、方法语义 M1-M6
│   ├── api-response.md           响应结构 S1-S5、状态码、分页
│   ├── database-schema.md        建表 T1-T13、命名原则、字段字典、UUID 主键
│   ├── database-index-sql.md     索引 I1-I11、SQL Q1-Q14
│   ├── config-middleware.md      中间件连接配置 C1-C6、环境变量、数据源命名
│   ├── time-money.md             时间与金额的存储、传输、运算与单位契约
│   ├── frontend-presentation.md  产品路径、页面目录、iframe/SDK、资源包、locale/RTL 与时间
│   ├── contract.md               跨端契约：两条可校验的边、检查码、记录规范
│   ├── lang-{java,go,node,python}.md   四种语言的落地写法
│   ├── execution.md              检查、快搜、备份恢复、项目接入与维护
│   ├── setup-guide.md            环境要求、权限与降级
│   └── decisions.md              活动决策、取舍与旧前端规范撤销记录
├── scripts/
│   ├── update.py         手动检查版本并更新安装包（显式触发）
│   ├── search.py         只读规范快搜（定位不替代必读约束）
│   ├── check.py          单文件合规检查（纯标准库，退出码 0/1/2）
│   ├── contract.py       跨端契约抽取与一致性校验
│   ├── rules.json        活动规则表，增删规则改这里
│   ├── backup.py         改前快照与回滚
│   ├── init_rules.py     生成项目侧规则文件（默认预演）
│   ├── path_safety.py    三个写入脚本共用的真实路径与链接边界
│   └── check_environment.py  只读环境观察，不安装、不联网、不启动外部命令
└── tests/
    ├── run.py            隔离回归，运行时创建临时夹具；不附带 Demo
    └── mutation.py       六个定向内存变异，验证关键回归能发现故障
```

## 环境要求

| 项 | 要求 |
|---|---|
| Python | **3.7 及以上**。脚本与测试只用标准库（`argparse` / `json` / `re` / `pathlib` / `hashlib` / `shutil`），**不需要 pip install**。语法与 API 按 3.7 校验，回归保留低版本兼容检查 |
| 系统 | Windows / macOS / Linux；写入前拒绝软链、junction及Windows reparse路径，系统兼容性本轮未运行验证 |

`python` 在部分系统上指向 Python 2。命令里直接用 `python3` 更保险。普通规范阅读可只用平台原生读取搜索；脚本不需要 Node、账号或真实凭据。

按 `skill-dependencies.json` 和 `references/setup-guide.md` 准备环境、权限及降级。环境观察通过 `--capability` 选择规范检索与静态检查、项目文件写入与恢复，只检查相关解释器、本地文件及权限提示，输出ready/partial/needs_setup/unavailable及limitations/recovery；纯规范阅读不要求写权限。环境脚本不启动外部命令、不探测账号或凭据、不试写、不安装。环境命令本身也须预检与具体执行授权；只读结果不等于写入已验证。清单verified_at只表示本地源码要求核对日期，官方页面联网核验未执行。

执行证据按具体命令记录，不沿用历史 blocked 或通过状态。最近维护已在 Python 3.13.2 运行隔离回归及只读环境观察；不代表 Python 3.7 实机、完整变异、模型触发率或浏览器验收完成。不得修改外部检查器或移动配置绕过阻断。RSP02–RSP04 仅作候选提示：局部正则不能可靠区分错误响应与业务 code 字段，须人工结合 HTTP 状态核对，不作为确定违规阻断。

## 一、安装（各平台原生路径）

整个 `dev-standards/` 目录拷到对应位置即可：

| 平台 | 全局安装 | 项目级安装 |
|---|---|---|
| Claude Code | `~/.claude/skills/dev-standards/` | `.claude/skills/dev-standards/` |
| Codex CLI | `~/.codex/skills/dev-standards/` | `.codex/skills/dev-standards/` |
| Gemini CLI | `~/.gemini/skills/dev-standards/` | `.gemini/skills/dev-standards/` |
| Cursor | —（仅项目级） | `.cursor/skills/dev-standards/` |
| GitHub Copilot | — | `.github/skills/dev-standards/` |
| WorkBuddy | `~/.workbuddy/skills/dev-standards/` | `.workbuddy/skills/dev-standards/` |

平台是否支持 `SKILL.md` 自动发现取决于版本。即使不支持，也可把 `AGENTS.md` 交给它读，得到路由规则。

### 检查更新

手动安装 v2.3.0 或更新版本后，对助手说“检查 dev-standards 更新”，或从技能目录之外运行 `python -B "<skill>/scripts/update.py"`。脚本比较 GitHub `LeonKou/Skills` 的 `main` 与本地 `SKILL.md` 顶部 `version`；不同则备份并替换手动安装包，仅查询加 `--check-only`。同版本不更新，维护者发布新内容时须同步提升 `version`。源码仓库和市场安装包走原渠道；已有版本若没有此脚本，首次需手动更新到含脚本的版本。详见 `references/execution.md`。

### 全局装还是项目内装

两种都支持，脚本不需要改动，区别只在生成到项目的规则文件里怎么写路径：

| 安装位置 | 优点 | 代价 | 规则文件里的路径 |
|---|---|---|---|
| 全局（如 `~/.claude/skills/`） | 所有项目共用一份，升级只改一处 | 绝对路径只在本机有效 | 绝对路径 |
| 项目内（如 `.claude/skills/`） | 路径可提交共享，团队一致 | 每个项目各存一份，升级要逐个更新 | `./` 开头、相对项目根 |

`init_rules.py` 会自动判断（`--path-style auto`）：Skill 目录在项目根之下就写相对路径，否则写绝对路径。可用 `--path-style rel` / `--path-style abs` 强制。

项目内安装要把 skill 目录纳入版本控制，确认 `.gitignore` 没有整体忽略 `.claude/`、`.cursor/` 等目录。

## 二、接入项目（生成规则文件）

下面命令里的 `<skill>` 指本目录的绝对路径。不要用 `scripts/init_rules.py` 这种相对路径——在项目目录执行时，它指向项目而不是 Skill。

```bash
# 不确定安装位置时先定位
python "<skill>/scripts/check.py" --where
# 先预演（默认就是预演）
python "<skill>/scripts/init_rules.py" --root <项目根> --target all --dry-run
# 确认后写入
python "<skill>/scripts/init_rules.py" --root <项目根> --target all --apply
```

| target | 生成文件 | 谁读 |
|---|---|---|
| `agents` | `AGENTS.md` | Codex、Cursor、Copilot、Jules、Zed、Warp、opencode、Amp、Factory… |
| `claude` | `CLAUDE.md`（只有一行 `@AGENTS.md`） | Claude Code |
| `cursor` | `.cursor/rules/dev-standards.mdc` | Cursor（frontmatter 用 `globs`） |
| `copilot` | `.github/copilot-instructions.md` | GitHub Copilot |
| `gemini` | `GEMINI.md` | Gemini CLI |
| `workbuddy` | `.codebuddy/rules/dev-standards.mdc` | WorkBuddy / CodeBuddy（frontmatter 用 `paths`） |

- 项目根没有 `AGENTS.md` → 新建。
- 已有但没有标记区 → **追加**标记区，保留原内容。
- 已有标记区 → 替换标记区，重复执行不会重复追加。
- `.mdc` 已存在且不是本脚本生成的 → **跳过**并提示，不覆盖。

## 三、四个跨平台陷阱

1. **Claude Code 默认不读 AGENTS.md**，读 `CLAUDE.md`；`--target claude` 生成 `@AGENTS.md` 导入，正文仍只有一份。
2. **Gemini CLI 默认不读 AGENTS.md**，读 `GEMINI.md`；使用 `--target gemini`，或在 `settings.json` 的 `context.fileName` 中包含 `AGENTS.md`。
3. **`CODEBUDDY.md` 优先于 `AGENTS.md`**，同目录只加载一份；已有前者时脚本会给出警告。
4. 单个规则文件超过约 **40000 字符会整份丢弃**，不是截断。入口只放路由和门禁命令，正文放 `references/`。

## 四、门禁（两道）

### 第一道：单文件合规

```bash
python "<skill>/scripts/check.py" src/ db/
```

- 退出 `0`：自动覆盖范围内无 error 级违规，不代表全部规范或业务已验收。
- 退出 `1`：有 error 级违规，不要声称完成。
- 退出 `2`：命令行或基础设施问题，包括路径/遍历/读取/解码、规则配置、未知检查器与执行失败；失败关闭。
- `--json` 机器可读；`--min-level error` 只看阻断项；`--where` 显示安装位置。
- 默认跳过 Skill 自身；加 `--include-skill` 可扫自身，`tests/` 夹具始终不参与自扫描。

活动规则表为 `scripts/rules.json`。基础设施错误以 JSON 的 `infrastructure_errors` 单列，`passed=false`，不会冒充零违规通过。

| 分类 | 规则号 |
|---|---|
| 路由 | API01-API05（驼峰、下划线、谓词、路径变量、anonymous） |
| 响应 | RSP01-RSP06（统一包装类、分页字段名） |
| 数据库 | DB01-DB11（金额类型、外键、索引命名、必备字段、`is_` 前缀、主键类型、`gmt_` 旧命名、`select *`、无 WHERE、时间类型、金额非 bigint） |
| 中间件配置 | MW01-MW04（连接信息字面量、JDBC 写死主机、旧命名 `PG_DB_*`、数据源命名） |

**扫描全量代码，不区分新旧**：没有存量豁免、分目录白名单（D-31）。单行 `dev-standards:ignore` 只用于门禁确实判不了的单点场景，必须说明原因，不是存量豁免通道。

### 第二道：跨端契约对齐

跨文件比对前端调的 URL 后端有没有、实体字段表里有没有：

```bash
python "<skill>/scripts/contract.py" snapshot --root .   # 首次建立基线
python "<skill>/scripts/contract.py" check --root .      # 后续 diff + 一致性
```

| 边 | 级别 | 为什么 |
|---|---|---|
| 前端 URL ↔ 后端路由 | error | 字符串能精确比，误报极低 |
| 实体字段 ↔ 表字段 | error | 列名能精确比 |
| 接口响应字段 ↔ 实体字段 | 不做 | VO 裁剪与字段改名是合法设计，硬比会误报 |

检查码：`CF01` 调用无路由、`CF03` 实体字段表里没有、`CF05` 映射表不存在；`CF02` / `CF04` 仅提示。`test/`、`tests/`、`mock/`、`fixtures/` 默认不扫，加 `--include-tests` 才纳入；没抽到要素会明确提示，不等于已校验。

契约变更必须由脚本生成骨架封存，不要手写：

```bash
python "<skill>/scripts/contract.py" log --root . --slug device-status --apply
```

记录头的 `contract-state` 指纹绑定当前状态，防止同日后续改动被旧记录蒙过。`log --apply` 同时推进基线，必须整批改完再跑；`--no-snapshot` 可关掉推进。`.dev-standards/contract.json` 与 `changes/` 都要入库，否则跨会话 diff 失效。支持语言、误报处理与生命周期见 `references/contract.md`。

## 五、回滚

```bash
python "<skill>/scripts/backup.py" --root <项目根> save src/DeviceController.java --tag before-fix
# 修改并检查后，如需恢复：
python "<skill>/scripts/backup.py" --root <项目根> restore --all          # 预演
python "<skill>/scripts/backup.py" --root <项目根> restore --all --yes    # 实际恢复
```

快照落 `<项目根>/.dev-standards/backup/<时间戳-唯一标识>/`，独占创建。`--root` 要给已确认项目根，不给则按当前目录；恢复不带 `--yes` 只预演。

三个写入脚本共用真实路径/祖先链边界，拒绝项目外路径、链接/重解析点、非普通文件与规则来源写入。恢复先校验全部所选相对路径、大小和 SHA256；目录目标拒绝。执行前排除并发目录置换，不承诺恶意竞态防御或多文件全量事务。contract记录预演不创建目录；slug仅接受1—64字符的中文、英文、数字、连字符或下划线安全文件名；记录排他创建，基线用唯一临时文件原子替换。

| 路径 | 是否入库 | 原因 |
|---|---|---|
| `.dev-standards/contract.json` | 是 | 跨会话 diff 基线 |
| `.dev-standards/changes/` | 是 | 团队共享的变更记录 |
| `.dev-standards/backup/` | 否 | 本机临时完整文件快照 |

`.gitignore` 添加 `.dev-standards/backup/`。

## 六、回归测试（先静态预检与执行确认）

修改脚本或规则后运行隔离回归。当前重建测试使用标准库和临时夹具，不依赖已删除的旧 fixtures 或 Demo。

```bash
python -B "<skill>/tests/run.py"
python -B "<skill>/tests/mutation.py"
```

v2.3.0 本次执行：24 项隔离回归通过（含前端文档契约一致性与模拟技能更新，不是浏览器验收）；其中全部 27 条活动规则均有违规、合规、行级豁免三类矩阵（81个子场景），另含四语言路由、CF01/03/05、快照损坏拒绝、备份预演与实际恢复、全部接入目标和幂等性。6 个定向内存变异全部被测试检出。

新增可复用 `assets/communication/bridge.js`；API、白名单、协议与超时见前端 F4。启动 `python -B "<skill>/tests/browser_server.py"` 后，在浏览器访问 http://127.0.0.1:8766/ 点击运行验收。该入口仅服务回环测试，不是业务 Demo。历史浏览器记录为 12 项通过，仅覆盖当时最小 SDK；本次 v2.2.0 未重新运行浏览器，不据此证明新增产品前缀、资源包与语言协商契约。

以上不是历史测试全量恢复，不承诺穷尽全部输入。Python 3.7 只做语法模式验证，未实机运行；跨系统兼容及独立模型批量自动触发率不在现有环境证据内。当前平台没有独立模型评测调用接口，不能将人工场景判断或关键词匹配包装成模型触发率。测试运行创建临时文件并启动 Python 子进程；变异只在内存替换函数，不改源码。

## 七、维护规范

| 要改什么 | 改哪里 |
|---|---|
| 改规范之前 | 读 `references/decisions.md`；推翻追加「替代 D-x」，按已确认撤销范围封存历史 |
| 新单文件规则 | `scripts/rules.json`，`kind: regex` 或 `custom` |
| 规范正文 | 对应 `references/*.md`，规则表 `doc` 字段指向它 |
| 项目规则文案 | `AGENTS.md`，确认后用 `init_rules.py --apply` 同步 |
| 扩契约抽取语言/框架 | `scripts/contract.py` 对应 `routes_*` / `entities_*` |
| 改完任一项 | 先预检并确认隔离执行，再跑 `tests/run.py`；error补 `BAD_HITS`，info补正反边界；未执行明确记录 |

规则正文单点维护，SKILL.md / AGENTS.md 只做索引；已撤销的前端规范不通过历史决策或推导恢复。

## 八、为什么这样设计

`references/decisions.md` 记录活动规范的决定、原因、被否方案和代价；撤销的前端条目只在工作区归档保留历史。

| 疑问 | 决策 |
|---|---|
| 为什么共用入口、按任务加载 | D-01 |
| 为什么成功响应不包装、不留存量豁免 | D-06 |
| 为什么只硬校验两条边 | D-18 |
| 为什么交付前检查、不提供 hook 配置 | D-13 / D-14 |
| 为什么 UUIDv7 + `binary(16)`，swap 必须为0 | D-11 |
| 为什么连接信息全走环境变量、门禁只查字面量 | D-25 |
| 为什么基础设施错误退出2 | D-46 |
| 为什么旧前端规范不再生效 | D-55 |
| 为什么撤销 React 这套选型、当前保留什么 | D-59 |

## 九、项目侧的决策记在哪

项目根 `AGENTS.md` 的「规范决策记录」记这个项目的临时取舍、破例和未覆盖场景；`references/decisions.md` 记规范本身为什么这样定。两者不要混。
