# 接口路由规范

**何时读**：新增、修改或审查 HTTP 路由。响应同时读 `api-response.md`，框架写法读 `lang-*.md`。

## R 系列：路径结构

| 编号 | 规则 |
|---|---|
| R1 | 资源动作路径六段：`/api/{服务名}/{module}/v1/{controller}/{action}`；创建、更新、删除资源可省略 action，成为五段 |
| R2 | 不设置行业专用路径段或实例标识特例；业务参数按 M4 传递 |
| R3 | 开放前缀 `/api/open/{服务名}/...` 由网关配置；内部复用接口代码不硬写 open |
| R3a | 仅专为第三方开发的开放接口允许在代码中声明 open 前缀 |
| R4 | 内部接口使用 `/api/inner/{服务名}/...`，网关不对外路由；前缀不替代鉴权 |
| R5 | 移动端使用 `/api/mobile/{服务名}/...`；PC 不加 pc 前缀 |
| R6 | 匿名接口在版本号后使用 `anonymous`：`/api/account/profile/v1/anonymous/session/detail`；禁止继续使用 visitor；匿名也须限流和输入校验 |
| R7 | 全小写，多单词用连字符；禁止驼峰、下划线和含义不清的连写 |
| R8 | 单个命名段最多三个单词，尽量两个；避免 manage/service/info 等无信息后缀 |
| R9 | 从 v1 起；升版须后端负责人确认，不为普通字段修改随意升版 |

`controller` 使用单数资源名；`action` 表示资源形态，如 list、detail、tree、page、export、import、count。

## M 系列：方法与参数

| 编号 | 规则 |
|---|---|
| M1 | 业务方法使用 GET/POST/PUT/DELETE/PATCH；标准 HEAD、OPTIONS 由基础设施按协议处理，不用于业务变更 |
| M2 | 路径不出现 add/get/update/delete/create/save/modify/query/remove 等操作谓词 |
| M3 | POST 创建或提交业务处理；PUT 幂等整体更新；PATCH 部分更新；DELETE 删除；GET 只读 |
| M4 | 禁止 Path 变量传业务参数，无实例标识例外；ID、筛选、分页与公共参数放 query |
| M5 | 列表用 list；批量删除用 query ids；超过 50 个 ID 可使用 POST + JSON body，契约注明批处理语义 |
| M6 | 提交类接口保证业务幂等，明确幂等键、作用域和有效期；查询不得修改业务数据 |

创建、更新内容放 JSON body；鉴权令牌放 header。公共业务参数不放 body 或 header。标准协议头（Accept-Language、Content-Type 等）不受公共业务参数限制。

## 示例

| 业务 | 写法 |
|---|---|
| 创建用户 | `POST /api/account/profile/v1/user` |
| 更新用户 | `PATCH /api/account/profile/v1/user?id=xxx` |
| 用户详情 | `GET /api/account/profile/v1/user/detail?id=xxx` |
| 用户列表 | `GET /api/account/profile/v1/user/list?pageIndex=1&pageSize=20` |
| 删除用户 | `DELETE /api/account/profile/v1/user?id=xxx` |

## 自检

核对服务与 module、五/六段基础结构及额外访问前缀；检查 anonymous、小写连字符、无业务路径变量、方法语义、参数位置、网关暴露与鉴权边界。完整结构和鉴权仍需人工核对，不能由局部命名正则推断全部合规。
