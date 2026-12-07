# 前端工程与母版通信规范

**适用范围**：新增、修改、审查前端页面、工程目录、依赖、母版、iframe、语言方向与时间显示时必读。

## F1 Buildless 与组件选型

- 使用 HTML、CSS、浏览器原生 JavaScript ES Modules 与 Web Awesome。业务开发和部署不以编译、打包为前置条件。
- 不直接交付 JSX、TypeScript、Sass 等需转换源码，不默认引入 React、Vite、Webpack 或 Tailwind 构建链。
- 允许使用上游已构建资源，固定版本，不使用 latest。Web Awesome 自托管直接加载采用官方 dist-cdn 浏览器发行资源，保留模块、图标及资产目录关系。
- 官方仓库：https://github.com/shoelace-style/webawesome 。官方文档：https://webawesome.com/docs 。不默认依赖付费组件，不将自制组件冒充官方组件。
- 使用 HTTP 静态服务，不以 file:// 双击作为模块与通信验收方式。不要求生成 Demo。

## F2 页面级工程目录

```text
frontend/
├── index/
│   ├── html/index.html
│   ├── js/index.js
│   ├── css/index.css
│   ├── dependency/
│   │   ├── shared/
│   │   │   ├── communication/
│   │   │   ├── styles/
│   │   │   └── i18n/
│   │   └── vendor/
│   │       └── webawesome/
│   └── images/
├── user-list/
│   ├── html/index.html
│   ├── js/index.js
│   ├── css/index.css
│   ├── dependency/
│   └── images/
└── user-detail/
    ├── html/index.html
    ├── js/index.js
    ├── css/index.css
    ├── dependency/
    └── images/
```

- index 专用于母版页；业务页面目录小写英文、多词连字符，示例业务名称不是必须创建的页面。
- 页面独占 HTML、JS、CSS、依赖、图片分别归本页对应子目录。按需创建，不生成无用空目录。
- 多页面共享第一方资源放 index/dependency/shared，第三方资源放 index/dependency/vendor，共享图片放 index/images。
- 不跨业务页面引用私有资源；需要复用时提升至公共目录，不复制多份维护。
- 母版实体入口为 index/html/index.html，站点根路径可由静态服务映射，不复制第二份入口。
- 统一管理部署基路径。注入资源由母版解析完整 URL，不依据子页深度猜测；CSS 内 url 相对样式表解析。

## F3 母版与同源 iframe

- 母版同时具备顶部栏、侧边菜单与 iframe 内容区，菜单控制 iframe 地址；子页面负责业务内容。
- iframe 加载同源业务页面。同源指协议、主机与端口均相同，仅域名相同不充分。
- 母版负责公共框架、全局处理和嵌入生命周期，通过标准通信 SDK 通知子页及时应用全局变化。

## F4 SDK 与 CSS 注入

- 母版在子文档可访问后注入统一 SDK JavaScript 与所需 CSS 链接，使用可信部署基路径和受控资源白名单。
- 禁止 Query、Cookie 或消息任意指定脚本和 CSS URL，禁止任意脚本执行消息。
- 按资源标识与版本去重，处理加载成功与失败；提供就绪握手、初始完整状态、更新通知、子页事件及错误反馈。
- 子页刷新或导航后重新接入；就绪前保留最新状态，就绪后同步；重复通知不能累加副作用或监听器。
- 使用随包 `assets/communication/bridge.js` 作为可复用最小实现，复制至 index/dependency/shared/communication/bridge.js；不是 Demo。协议 dev-standards/1，消息 connect/ready/state/event；状态只允许 locale 与递增 revision，事件只允许 refresh/close。通过 DevBridge.mount(iframe, {sdk, css, allowedResources, state, timeout, onError, onEvent}) 接入，返回 update/reconnect/dispose；默认超时 5000ms，业务可显式配置。子页注入后自动接入，devbridge:state 事件供页面刷新翻译等业务，DevBridgeChild.emit 发送白名单事件。新增状态字段或事件必须同时扩展校验及测试，不可任意透传。
- 使用 postMessage 时精确设置 targetOrigin，校验 event.origin 与 event.source 对应实际 iframe 窗口。
- 遵守 CSP 与 sandbox，失败时可见报错，不关闭安全机制、不伪装同步成功。
- 公共 CSS 限定作用范围；Web Awesome 使用官方主题变量和公开扩展接口，不假定普通 CSS 能穿透 Shadow DOM。

## F5 多语言与 RTL

- 至少支持简体中文 zh-Hans、繁体中文 zh-Hant、英语 en、阿拉伯语 ar，使用 BCP 47 标签，需要地区区分时再扩展。
- 优先级固定为 URL Query locale > Cookie locale > HTTP Accept-Language。按支持列表校验，无效或不支持则继续下一来源；值不得直接拼接资源路径。
- Accept-Language 由服务端或静态服务前置层读取并提供匹配结果，处理语言权重；浏览器脚本不能直接读取当前页面请求头。纯静态缺少该能力时明确降级，不能以 navigator.language 冒充请求头。
- 项目明确最终默认语言和地区标签映射，不静默猜繁简体。运行时切换同步母版与子页翻译、lang、dir；已有 URL locale 必须与新选择一致。
- 阿拉伯语 RTL，中文和英语 LTR。采用逻辑方向属性，检查导航、控件、语义图标和混排，不只翻转文字对齐。
- 公共语言能力和资源归 index/dependency/shared/i18n，页面私有语言资源归页面目录。

## F6 时间契约

- 所有日期、时间发送和接收均为 UTC epoch 毫秒整数。JSON 使用 number，Query 使用整数十进制文本；不传格式化字符串，不混用秒。
- 按客户端当前时区显示 YYYY-MM-DD HH:mm:ss，24 小时制、补零，固定日期排列及数字形态不随语言改变；不得截取 toISOString 的 UTC 日期冒充本地显示。
- 输入由客户端转换为毫秒后提交，区间使用本地边界、左闭右开；夏令时下不能固定加 24 小时代替次日本地边界。
- 校验合法整数、日期范围和 JavaScript 安全整数范围；拒绝无效日期，不把缺失值当 epoch 0，不按位数猜测并自动修正秒。
- 仅选择日期时具体毫秒锚点由业务契约明确；同一时间戳在不同时区可能显示不同日期，不承诺生日等日期跨时区不变。

## F7 验证边界

- 分别记录规范保存、静态检查、浏览器运行与用户验收，不相互替代。
- 实现后验证首次与重复注入、就绪前更新、刷新恢复、资源失败、语言来源优先级、阿拉伯语 RTL、多时区与夏令时。
- SDK API 与默认超时按 F4；视觉风格由业务定义，默认语言和日期锚点必须显式配置。SDK 仅同步协议状态，不替代页面翻译实现；不从历史源码恢复主题编辑器、双主题、圆角、个性化存储或抽屉替代等旧要求。
- 本规范不附带演示工程；组件依赖不可用时报告故障，不用伪造组件或静默丢失功能代替。
