# Node.js 落地写法

**这份管什么**：把主规范（路由、响应、数据库）翻译成 Node.js 服务端的实际写法。
**何时读**：确认存在 Node.js 服务端代码、依赖或启动入口时，与主规范一起加载；仅浏览器 JS 或前端工具用 `package.json` 不触发。
**不覆盖主规范**：判定标准仍以 `api-routing.md`、`api-response.md`、`database-*.md` 为准。本文件的免编译与 Express 建议仅适用于 Node.js 服务端，不限定前端业务编译策略；前端遵循 `frontend-presentation.md` 的 Buildless + Web Awesome 方案。

## 零、免编译优先

- **不用 TypeScript 编译链**，不用 `tsc` / `ts-node` / bundler。直接写可运行的 `.js`
- 需要类型约束时用 JSDoc 注解（VSCode 能识别，不产生构建步骤）
- ESM（`"type": "module"`）或 CommonJS 都行，一个项目内统一
- 框架优先 Express 5（无需编译）；需要更轻可以用 Node 原生 `http` + 简单路由表

## 一、路由

```js
import express from 'express';
const app = express();

const device = express.Router();
device.get('/detail', h.deviceDetail);   // GET .../device/detail?id=xxx
device.get('/list', h.deviceList);
device.post('/', h.deviceCreate);
device.patch('/', h.devicePatch);
device.delete('/', h.deviceDelete);

// R1：前缀 + module + 版本 + controller
app.use('/api/asset/catalog/v1/device', device);

```

要点：

- `express.Router()` 挂在 controller 级路径上，action 只在方法路径出现
- **不要用 `/:id` 传业务 ID**，一律 `req.query.id`
- 路由里不出现 `add` / `getList` 这类谓词
- 注册完打印一次路由表 `app._router.stack` 自查

## 二、响应：成功不包装

```js
export async function deviceDetail(req, res, next) {
  try {
    const id = req.query.id;
    if (!id) return fail(res, 400, 'PARAM_INVALID', '缺少参数 id');
    const vo = await svc.get(id);
    if (!vo) return fail(res, 404, 'DEVICE_NOT_EXIST', '设备不存在');
    res.status(200).json(vo);        // 直接返回业务对象
  } catch (e) { next(e); }
}
```

```js
export function fail(res, code, status, msg) {
  return res.status(code).json({ msg, code, status });
}
```

- 不要写 `res.json({ code: 200, msg: 'success', data })` 这类包装
- 无内容：`res.status(204).end()`，不要 `res.send('success')`
- 单字段：`res.json({ count: n })`

## 三、错误中间件

```js
class BizError extends Error {
  constructor(code, status, msg) { super(msg); this.code = code; this.status = status; }
}

// 必须四个参数，Express 才识别为错误中间件
app.use((err, req, res, next) => {
  if (err instanceof BizError) return fail(res, err.code, err.status, err.message);
  if (err.type === 'entity.parse.failed') return fail(res, 400, 'PARAM_INVALID', '请求体不是合法 JSON');
  console.error('[unhandled]', err);                        // 原文只进日志
  return fail(res, 500, 'INTERNAL_ERROR', '服务内部错误');
});
```

- 内部错误原文不要回给客户端
- `401` / `403` 允许由鉴权中间件直接 `res.status(401).end()`（S3 例外）
- Express 5 已支持 async 处理器的自动 catch，但显式 `try/catch` 更可控，推荐保留

## 四、分页

```js
export function normalizePage(q) {
  const pageIndex = Math.max(parseInt(q.pageIndex, 10) || 1, 1);
  const pageSize = Math.min(Math.max(parseInt(q.pageSize, 10) || 20, 1), 200);
  return { pageIndex, pageSize };
}

export function pageResult(pageIndex, pageSize, totalCount, data) {
  return {
    pageIndex,
    pageSize,
    totalCount,                                    // 数值，不要 toFixed 成字符串
    totalPage: pageSize ? Math.ceil(totalCount / pageSize) : 0,
    data: data ?? []                               // 必须空数组，不能 null
  };
}
```

`totalCount` 经常从 MySQL 的 `COUNT(*)` 拿到 `bigint`。`mysql2` 默认把超出安全整数范围的值转成字符串——分页总数不会超范围，但**金额字段会**。配置 `supportBigNumbers: true, bigNumberStrings: false` 并按字段显式转换，不要靠默认行为。

## 五、UUID ↔ binary(16)

```js
import { v7 as uuidv7 } from 'uuid';        // uuid v10+
import crypto from 'node:crypto';

// 生成
export const newId = () => uuidv7();        // 不要用 crypto.randomUUID()（v4）

// 字符串 → Buffer(16)
export function uuidToBuf(uuid) {
  return Buffer.from(uuid.replace(/-/g, ''), 'hex');
}

// Buffer(16) → 字符串
export function bufToUuid(buf) {
  if (!Buffer.isBuffer(buf) || buf.length !== 16) return null;
  const h = buf.toString('hex');
  return `${h.slice(0,8)}-${h.slice(8,12)}-${h.slice(12,16)}-${h.slice(16,20)}-${h.slice(20)}`;
}
```

`mysql2` 查询时把 `Buffer` 作为参数即可写入 `binary(16)`；读取时该列会返回 `Buffer`，用 `bufToUuid` 转回。建议在数据访问层统一做转换，业务层只见字符串：

```js
function mapRow(row) {
  if (!row) return null;
  const out = { ...row };
  for (const k of ['id', 'tenant_id', 'create_by', 'update_by', 'device_id']) {
    if (out[k] !== undefined) out[k] = bufToUuid(out[k]);
  }
  return out;
}
```

手工 SQL 用 `UUID_TO_BIN(?, 0)` / `BIN_TO_UUID(id)`，v7 时 swap 必须为 0。

## 六、JSON 与时间

- 时间字段**只传 UTC 毫秒整数**（`Date.now()`）；禁止 `new Date('2026-10-21 10:00')` 解析服务端字符串（各引擎行为不一致）。展示时按本地时区格式化。细则见 `time-money.md`
- `JSON.stringify` 会丢 `undefined` 字段、把 `BigInt` 抛异常——金额用 `Number` 存最小单位整数（安全上限 9e15 分），超大量级才转字符串。禁止浮点金额
- 空数组初始化 `[]`，避免 `null`

```js
export function fmtTime(d) {
  if (!d) return null;
  const p = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())} `
       + `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}.`
       + String(d.getMilliseconds()).padStart(3, '0');
}
```

## 七、数据库访问要点

- 只用占位符 `?`，**禁止字符串拼接**（`mysql2` 的 `query` 支持占位符，`execute` 走预编译更好）
- 每个业务查询带 `is_deleted = 0` 与 `tenant_id = ?`
- 批量插入按 500 行一批，用 `Promise.all` 并发时限制并发数（`p-limit` 或手写信号量），不要一次发 20 个连接
- 事务用 `conn.beginTransaction()` 显式管理，`try/finally` 保证 `rollback`

## 八、中间件配置：连接信息走环境变量

变量名与 Java 服务同一套（契约见 `config-middleware.md`），Node 侧用 `process.env` 读，`||` 回落默认值。下列凭据是演示值，接入项目时必须替换，生产环境必须通过环境变量覆盖：

```js
const config = {
  rabbitmq: {
    host: process.env.RABBITMQ_HOST || 'rabbitmq',
    port: parseInt(process.env.RABBITMQ_AMQP_PORT || '5672', 10),
    username: process.env.RABBITMQ_USERNAME || 'admin',
    password: process.env.RABBITMQ_PASSWORD || 'demo_password_change_me',
  },
  redis: {
    host: process.env.REDIS_HOST || 'redis',
    port: parseInt(process.env.REDIS_TCP_PORT || '6379', 10),
    password: process.env.REDIS_PASSWORD || 'demo_password_change_me',
  },
};
```

- 端口必须 `parseInt(..., 10)`，`||` 拿到的是字符串
- 禁止在代码里写死 host、账号、密码；用不到的中间件不读对应变量
- 拼连接串时 host / port / 凭据全部来自 env，不要出现 `amqp://rabbitmq` 这类字面量地址

## 自检清单

1. 有 `{ code, msg, data }` 包装吗？
2. 用了 `/:id` 路径传业务 ID 吗？
3. 错误中间件是三字段吗？内部错误原文泄露了吗？
4. 分页 `data` 可能为 `null` 吗？`totalCount` 是数值吗？
5. 主键用 `crypto.randomUUID()`（v4）吗？改 `uuidv7()`
6. `binary(16)` 读写都做 Buffer 转换了吗？
7. 有 `tsc` / bundler 等构建步骤吗？违反免编译要求
8. 中间件连接信息走 `process.env` 了吗？有写死的地址或密码吗？
