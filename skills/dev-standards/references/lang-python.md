# Python 落地写法

**这份管什么**：把主规范（路由、响应、数据库）翻译成 Python 的实际写法。
**何时读**：识别到 `requirements.txt` / `pyproject.toml` / `*.py` 时，与主规范一起加载。
**不覆盖主规范**：判定标准仍以 `api-routing.md`、`api-response.md`、`database-*.md` 为准。

## 零、技术选型

- Web 框架优先 **FastAPI**（解释执行，无编译）；轻量场景可用 Flask
- 依赖管理用 `requirements.txt` 或 `pyproject.toml`，锁定版本

## 一、路由（FastAPI）

```python
from fastapi import APIRouter, Query, Depends, HTTPException

router = APIRouter(prefix="/api/asset/catalog/v1/device", tags=["device"])

@router.get("/detail")
async def device_detail(id: str = Query(...)):          # M4：id 走 query
    vo = await svc.get(id)
    if vo is None:
        raise BizError(404, "DEVICE_NOT_EXIST", "设备不存在")
    return vo                                            # 直接返回业务对象


@router.get("/list")
async def device_list(page_index: int = Query(1, alias="pageIndex"),
                      page_size: int = Query(20, alias="pageSize", ge=1)):
    return await svc.page(max(1, page_index), min(page_size, 200))


@router.post("", status_code=201)
async def device_create(body: DeviceCreateDTO):
    return await svc.create(body)


@router.patch("")
async def device_patch(body: DevicePatchDTO):
    return await svc.patch(body)


@router.delete("", status_code=204)
async def device_delete(id: str = Query(...)):
    await svc.delete(id)
```

要点：

- `APIRouter(prefix=...)` 到 controller 级，action 只在方法路径出现
- 不使用路径变量传业务参数，一律 `Query`，无实例标识例外。

- 路由里不出现 `add` / `get_list` 这类谓词
- `alias` 用来保持 query 参数名为小驼峰，避免前端改造成本

## 二、响应：成功不包装

FastAPI 默认把返回值直接序列化成 JSON，正好符合 S1——**不要引入统一 `Resp` 模型**：

```python
# 对
return vo

# 错
return {"code": 200, "msg": "success", "data": vo}
```

- 单字段：`return {"count": n}`
- 无内容：`status_code=204`，函数返回 `None`
- 不要返回裸值：`return 42` 在 FastAPI 里会序列化成 `42`，违反 S1（必须对象）

## 三、异常：统一三字段

FastAPI 默认的 `HTTPException` 返回 `{"detail": "..."}`，不符合 S2，必须自定义处理器：

```python
from fastapi import Request
from fastapi.responses import JSONResponse

class BizError(Exception):
    def __init__(self, code: int, status: str, msg: str):
        self.code, self.status, self.msg = code, status, msg

@app.exception_handler(BizError)
async def biz_error_handler(request: Request, e: BizError):
    return JSONResponse(status_code=e.code,
                        content={"msg": e.msg, "code": e.code, "status": e.status})

@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, e: RequestValidationError):
    first = e.errors()[0] if e.errors() else {}
    loc = ".".join(str(x) for x in first.get("loc", []) if x != "query")
    return JSONResponse(status_code=400,
                        content={"msg": f"{loc} {first.get('msg','参数错误')}",
                                 "code": 400, "status": "PARAM_INVALID"})

@app.exception_handler(Exception)
async def unhandled_handler(request: Request, e: Exception):
    logger.exception("unhandled error")        # 原文只进日志
    return JSONResponse(status_code=500,
                        content={"msg": "服务内部错误", "code": 500, "status": "INTERNAL_ERROR"})
```

- `RequestValidationError` 一定要接管，否则参数校验失败返回的是 FastAPI 默认结构
- `401` / `403` 可用 `HTTPException` 或鉴权依赖直接返回（S3 例外）
- 内部错误原文不要回给客户端

## 四、分页

```python
from pydantic import BaseModel
from typing import Generic, TypeVar, List

T = TypeVar("T")

class PageResult(BaseModel, Generic[T]):
    pageIndex: int
    pageSize: int
    totalCount: int
    totalPage: int
    data: List[T]

def build_page(page_index: int, page_size: int, total: int, rows: list) -> PageResult:
    page_index = max(page_index, 1)
    page_size = min(max(page_size, 1), 200)
    total_page = (total + page_size - 1) // page_size if page_size else 0
    return PageResult(pageIndex=page_index, pageSize=page_size,
                      totalCount=total, totalPage=total_page, data=rows or [])
```

字段名在模型里也必须写成小驼峰（`pageIndex` 而非 `page_index`），否则序列化出去就是下划线，违反 S4。或者在模型上配 `alias_generator` + `populate_by_name`。**不要混用两种风格**——同一份 API 里一半下划线一半驼峰是最难排查的问题。

`total == 0` 时直接返回空页，不再查列表（Q4）。

## 五、UUID ↔ binary(16)

Python 3.14+ 标准库有 `uuid.uuid7()`；3.13 及以下用 `uuid_utils`（Rust 实现，快）：

```python
import uuid
from uuid_utils import uuid7          # Python < 3.14

def new_id() -> str:
    return str(uuid7())                # uuid v7，时间有序
    # Python 3.14+: return str(uuid.uuid7())
```

不要用 `uuid.uuid4()` 做主键。

存储转换（`binary(16)`）：

```python
def uuid_to_bytes(u: str) -> bytes:
    return uuid.UUID(str(u)).bytes           # 16 字节，大端，与 Java/Go/Node 一致

def bytes_to_uuid(b: bytes) -> str:
    if b is None or len(b) != 16:
        return None
    return str(uuid.UUID(bytes=b))
```

SQLAlchemy 里用自定义类型，避免每处手工转换：

```python
from sqlalchemy import types

class Uuid16(types.TypeDecorator):
    impl = types.BINARY(16)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return uuid_to_bytes(value) if value else None

    def process_result_value(self, value, dialect):
        return bytes_to_uuid(value) if value else None
```

SQLAlchemy 2.x 有内置 `Uuid(as_uuid=True)`，MySQL 方言下会存 `CHAR(36)`；要 `binary(16)` 就用上面的自定义类型。

手工 SQL 用 `UUID_TO_BIN(?, 0)` / `BIN_TO_UUID(id)`，v7 时 swap 必须为 0。

## 六、JSON 与时间

- 时间字段**只传 UTC 毫秒整数**（`int(time.time() * 1000)`）；禁止把 `datetime` 直接入库或作为响应字段（Pydantic 默认输出 ISO8601 字符串）。细则见 `time-money.md`
- 服务端全程 UTC 毫秒整数，**不做时区换算**；时区只在客户端渲染时处理一次
- 空列表用 `[]`，不要返回 `None`
- 金额用 `int` 存**最小货币单位整数**（CNY=分），配 `currency` 字段；`Decimal` 只在最后格式化时用，不进存储与传输。细则见 `time-money.md`

## 七、数据库访问要点

- SQLAlchemy 或 `aiomysql` / `pymysql`，**永远用参数绑定**，禁止 f-string 拼 SQL
- 每个业务查询带 `is_deleted = 0` 与 `tenant_id = ?`
- 异步框架（FastAPI）里不要用同步驱动阻塞事件循环，用 `aiomysql` / `asyncmy` / SQLAlchemy async
- 批量插入分批 500 行

## 八、中间件配置：连接信息走环境变量

变量名与 Java 服务同一套（契约见 `config-middleware.md`），Python 侧用 `os.environ` 读，带默认值回落。下列凭据是演示值，接入项目时必须替换，生产环境必须通过环境变量覆盖：

```python
import os

def env(name, default):
    return os.environ.get(name, default)

RABBITMQ = {
    "host": env("RABBITMQ_HOST", "rabbitmq"),
    "port": int(env("RABBITMQ_AMQP_PORT", "5672")),
    "username": env("RABBITMQ_USERNAME", "admin"),
    "password": env("RABBITMQ_PASSWORD", "demo_password_change_me"),
}
REDIS = {
    "host": env("REDIS_HOST", "redis"),
    "port": int(env("REDIS_TCP_PORT", "6379")),
    "password": env("REDIS_PASSWORD", "demo_password_change_me"),
}
```

用 pydantic-settings 的项目把变量收进 Settings 类，默认值写在类里，语义与 `${VAR:默认值}` 一致：

```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    rabbitmq_host: str = "rabbitmq"
    rabbitmq_amqp_port: int = 5672
    redis_host: str = "redis"
    redis_tcp_port: int = 6379
```

- 端口等数值字段转 `int`，不要拿字符串直接连
- 禁止在代码里写死 host、账号、密码；用不到的中间件不读对应变量

## 自检清单

1. 有 `{"code":200,"data":...}` 包装吗？
2. 用了 `/{id}` 路径参数传业务 ID 吗？改 `Query`
3. 接管了 `RequestValidationError` 吗？参数错误返回三字段吗？
4. 分页字段名是小驼峰吗？`data` 可能是 `None` 吗？
5. 主键用 `uuid4()` 吗？改 v7
6. `binary(16)` 读写都转换了吗？
7. SQL 有 f-string 拼接吗？
8. 中间件连接信息走 `os.environ` 了吗？有写死的地址或密码吗？
