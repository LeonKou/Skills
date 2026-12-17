# 前端工程与母版通信规范

**适用范围**：新增、修改、审查页面路径、目录、母版与 iframe、通信 SDK、公共资源包、多语言及时间处理时必读。

## F1 规范边界

- 新建前端按产品选择一套方案，母版和业务子页采用同一方案；已有项目沿用已确认方案，不因本规范自动迁移。项目记录选型及理由。第三方依赖锁定版本，核对许可、资源完整性和 CSP 兼容性。
- **A：编译方案。** 使用 React + Vite + Tailwind CSS + shadcn/ui，构建后部署产物。面向复杂状态、较高组件复用或长期迭代的应用优先考虑。Vite 配置产品部署基路径；为母版与 iframe 子页提供可独立加载和刷新的入口，不把 iframe 子页仅实现为母版内部组件。
- **B：免编译方案。** 业务使用浏览器直接执行的 HTML、CSS 和原生 ES Modules，不要求项目在部署前编译或打包业务代码。样式用 Tailwind CSS，基础组件用 Web Awesome 或 Shoelace（二选一），状态与交互默认用 Alpine.js，也可选择 Preact + HTM（二选一，不混用）。采用可直接加载的固定版本浏览器发行资源，可自托管或使用经审批的 CDN；不引入 JSX、TypeScript 或运行时 Babel。
- B 的 Tailwind Play CDN 仅供本地开发和原型；生产加载已生成且覆盖所用类名的静态 CSS（可在独立资源流程预生成并随交付分发）。若又要求生产 Tailwind、又禁止任何来源的预生成 CSS，则条件不成立，不用 Play CDN 兜底。
- 不指定顶部栏、侧边菜单、配色、圆角、阴影、抽屉、Tab、字体或动画效果。主题、动效、字体、交互只约束资源组织与安全加载机制，具体内容由产品定义。
- 使用 HTTP(S) 环境验收，不以 file:// 双击为依据。不要求生成 Demo 或预置几十套资源。

## F2 页面级工程目录

保留 html/js/css/dependency/images 的页面级归属约定；仅按需创建，不生成空目录。构建项目可保留原生源码布局，但交付资源须有对应的页面私有/共享归属与稳定路径映射，不强制改造工具生成的 chunk 目录。

```text
frontend/
├── index/
│   ├── html/index.html
│   ├── js/index.js
│   ├── css/index.css
│   ├── dependency/
│   │   ├── shared/
│   │   │   ├── communication/bridge.js
│   │   │   ├── i18n/
│   │   │   ├── themes/
│   │   │   ├── motions/
│   │   │   ├── fonts/
│   │   │   └── interactions/
│   │   └── vendor/
│   └── images/
└── user-list/
    ├── html/index.html
    ├── js/index.js
    ├── css/index.css
    ├── dependency/
    └── images/
```

- index 专用于母版；业务页面目录小写英文、多词连字符。页面独占 HTML、JS、CSS、依赖、图片归本页对应目录。
- 共享第一方资源归 index/dependency/shared，第三方资源归 index/dependency/vendor，共享图片归 index/images。不跨业务页面引用私有资源，不复制多份共享实现。
- 工程目录不等于公开 URL。上图为方案 B 的源码组织，母版入口为 `index/html/index.html`；方案 A 使用 Vite 的入口声明与构建产物，不强制手写该文件或复制第二份入口。两套方案都将母版映射到 `/{product}/`，并保持子页深链可用。

## F3 产品页面路径与网关

- 每个产品声明唯一稳定、小写连字符命名的前缀 `/{product}/`，统一配置 basePath，不在各页散落硬编码。
- 母版、内容页、共享及私有静态资源的公开 URL 均在此前缀下。例如 `/access-console/`、`/access-console/user-list/`、`/access-console/index/dependency/shared/i18n/en.json`；access-console 仅为示例。
- 页面名放路径，ID、筛选等业务参数放 Query。页面路由映射至物理文件，不暴露磁盘路径，不依据页面深度猜资源位置。
- 网关明确是否剥离前缀，应用和静态服务只在约定层处理一次；保持尾斜杠及重定向一致，保留合法 Query。验证非根路径下资源加载、iframe 导航、深链刷新、404 与重定向。
- 统一解析 URL，basePath 必须是受控同源目录；拒绝路径穿越、越界及跨产品导航注入。CSS 内 url 相对样式表解析，不假定相对 HTML。
- API 仍遵循 api-routing.md 的 `/api/{服务名}/...`，不自动添加页面产品前缀。页面网关路由与 API 服务路由分别声明，路径隔离不替代鉴权。

## F4 母版、iframe 与通信 SDK

- 保留母版页＋同源 iframe 内容页。母版负责承载、导航协调、公共上下文及 iframe 生命周期，子页负责业务内容；不固定导航位置与样式。
- 同源必须协议、主机、端口一致。跨源不能直接访问 DOM 或注入，须另行约定合作预接入，不把同源 SDK 冒充跨源实现。
- 子文档可访问后接入统一 SDK；可注入受控脚本，CSS 按需加载，不作为通信前置依赖。资源从可信基路径和白名单解析，禁止 Query、Cookie 或消息任意指定脚本/CSS URL。
- 协议包含版本、会话、就绪握手、初始完整状态、递增修订、更新通知、白名单事件、超时及错误反馈。就绪前保留最新状态，刷新后重新接入；重复注入、重连、通知不得累加副作用，销毁时清理监听器。
- postMessage 精确指定 targetOrigin，同时校验 origin、source、会话和消息结构；禁止任意执行及透传未定义字段。遵守 CSP 与 sandbox，失败可见报错，不关闭安全机制或伪装成功。
- 随包 assets/communication/bridge.js 是最小同源实现，可复制至共享 communication 目录：协议 dev-standards/1，消息 connect/ready/state/event；状态只含 locale 与递增 revision，事件只含 refresh/close。DevBridge.mount(iframe, {sdk, css, allowedResources, state, timeout, onError, onEvent}) 返回 update/reconnect/dispose，默认超时 5000ms。css 可为空；子页监听 devbridge:state，使用 DevBridgeChild.emit 发事件。
- **实现边界**：随包 SDK 仅支持 zh-Hans、zh-Hant、en、ar 的精确匹配，不提供资源包选择、持久化、完整语言协商或资源加载确认。需要其他语言或资源选择同步时，扩展并版本化协议、白名单和测试，或接入经验证的统一 SDK；不得直接向现有 state 塞入扩展字段。

## F5 公共资源包管理

- 在共享目录分别管理 i18n、themes、motions、fonts、interactions；每类可扩展多套独立资源，不将选项硬编码在母版或各子页，数量由实际需求决定。
- 每类维护 manifest.json，至少定义 schemaVersion、defaultId、entries；每项定义稳定 id、version、受控相对资源路径及必要元数据。默认项必须存在，ID 唯一，路径限定在所属资源根；源码布局不同须提供交付映射。
- i18n 存语言文件/包；themes 存主题令牌和样式；motions 存动效参数和效果；fonts 存字体文件、声明和许可；interactions 存交互配置/模块。多文件资源可设子目录，不要求每包仅一个文件。
- 字体元数据声明语言覆盖、字重、回退字体和加载策略；动效遵守 prefers-reduced-motion。交互包不改变业务权限或数据语义，不用配置字符串拼接代码，不强制抽屉、Tab 等具体形态。
- 项目声明每类默认项、选择来源、优先级及是否按产品持久化。通过清单 ID 选择，不接受任意 URL；非语言资源不自动套用 locale 的 URL/Cookie 优先级。
- 嵌入场景以母版选择为权威，通过版本化 SDK 同步所选 ID 和修订；子页加载兼容资源并反馈结果。不跨 iframe 共享 JS 实例，不以父文档样式生效推断子文档生效。
- 切换处理并发和过期响应、去重、失败回退和旧资源卸载；成功加载后才确认生效，失败保留上一有效版本或回退明确默认项并报错。不静默部分切换，不宣称多文档天然原子更新。
- 共享资源显式版本化并协调缓存。翻译/样式数据按安全结构解析；交互可执行模块仅由构建或部署可信白名单提供，不能由用户输入指定。遵守 CSP 与字体许可。

## F6 多语言与方向契约

- 使用 BCP 47 标签。项目声明支持列表、默认语言和地区映射，不强制固定数量，不凭 zh 静默猜繁简体。匹配大小写不敏感，输出规范化支持标签。
- 优先级固定为有效 URL Query `locale` ＞有效 Cookie `locale` ＞ HTTP `Accept-Language` 协商结果 ＞项目默认语言。空值、畸形值和不支持值继续下一来源；重复 Query/Cookie 须拒绝歧义或声明确定规则。
- Cookie 固定名 locale，Path 为 `/{product}/`，默认 host-only；HTTPS 设置 Secure，声明 SameSite 与有效期。仅保存语言偏好，不存凭据。统一写入方；需客户端读写时不可同时要求 HttpOnly。旧同名根路径 Cookie 的清理迁移须单独处理，不能依赖请求头携带 Path。
- 服务端或网关解析 Accept-Language 的 q 权重，q=0 不参与，同权重按声明顺序；明确通配符和地区回退策略，不将 en-US 必须精确等于 en 当作完整协商。原始值不可拼接资源路径。
- 浏览器不能直接读当前文档请求头，由服务端通过受控初始化数据提供结果。纯静态缺少能力须明确降级；navigator.languages 只能作为声明的降级来源，不能冒充请求头。
- 切换协调 URL locale、产品 Cookie、母版与子页，刷新不被旧 URL 覆盖，导航保留选择。嵌入子页以母版为准；独立打开按相同来源规则初始化，不自行覆盖全产品选择。
- 同步翻译、document.lang 与 dir，方向取所选语言元数据；采用逻辑方向属性，处理混排与方向敏感语义，不仅改变文字对齐。
- 共享缓存若因请求头改变响应，正确设置 Vary；Cookie/个性化结果采用匹配缓存键或禁用共享缓存，避免跨用户串语言。

## F7 时间与验证边界

- 沿用 time-money.md：UTC epoch 毫秒整数；JSON 使用 number，Query 使用整数十进制文本。客户端当前时区显示 YYYY-MM-DD HH:mm:ss，24 小时制、补零，排列和数字形态不随语言改变；不回传展示字符串，不截取 toISOString 冒充本地日期。
- 校验整数、日期范围和 JavaScript 安全整数范围，不将缺失值当 0，不按位数猜秒。区间按本地边界转换且左闭右开；夏令时不固定加 24 小时代替次日本地边界。
- 仅日期字段仍遵循现有 T6 毫秒契约，必须声明锚点及跨时区语义；未声明不自行转换。本次不修改全栈日期存储类型，不引入字符串例外。
- 规范保存、静态检查、脚本测试、浏览器运行和用户验收分别记录。现有检查器不自动验证页面前缀、资源包和语言协商，须另列人工/运行证据。
- 项目验收覆盖非根产品路径、网关前缀、深链刷新、资源归属；首次/重复接入、就绪前更新、刷新、来源拒绝、超时及 CSP；资源默认/切换/并发/失败回退/子页确认；语言优先级、权重回退、Cookie 隔离、lang/dir；多时区和夏令时。
- SDK 扩展未实现时标记缺口，不以规范代替实现，不沿用历史浏览器测试证明新增能力。
