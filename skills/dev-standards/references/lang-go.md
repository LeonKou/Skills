# Go 落地写法

**这份管什么**：把主规范（路由、响应、数据库）翻译成 Go + Gin 的实际写法。
**何时读**：识别到 `go.mod` / `*.go` 时，与主规范一起加载。
**不覆盖主规范**：规则判定标准仍以 `api-routing.md`、`api-response.md`、`database-*.md` 为准。

## 一、路由

```go
r := gin.New()
r.Use(gin.Recovery(), middleware.RequestID())

// R1：服务前缀 + module + 版本 + controller 作为 Group
device := r.Group("/api/asset/catalog/v1/device")
{
    device.GET("/detail", h.DeviceDetail)   // M4：id 走 query
    device.GET("/list", h.DeviceList)
    device.POST("", h.DeviceCreate)         // M3：创建
    device.PATCH("", h.DevicePatch)         // M3：部分更新
    device.DELETE("", h.DeviceDelete)       // ?id=xxx 或 ?ids=a,b,c
}

```

要点：

- Group 路径只到 controller 级，action 在方法上
- **不要用 `:id` 传业务 ID**。Gin 的 `:param` 就是 path 变量，业务 ID 一律 `c.Query("id")`
- 路由里不出现谓词段（`/add`、`/getList`）
- 注册后跑一次 `r.Routes()` 打印，确认没有意外的路径变量

## 二、响应：成功不包装

```go
func (h *Handler) DeviceDetail(c *gin.Context) {
    id := c.Query("id")
    if id == "" {
        respondError(c, 400, "PARAM_INVALID", "缺少参数 id")
        return
    }
    vo, err := h.svc.Get(c.Request.Context(), id)
    if err != nil {
        respondErr(c, err)      // 统一错误映射
        return
    }
    c.JSON(http.StatusOK, vo)   // 直接返回业务对象
}
```

```go
type apiError struct {
    Msg    string `json:"msg"`
    Code   int    `json:"code"`
    Status string `json:"status"`
}

func respondError(c *gin.Context, code int, status, msg string) {
    c.AbortWithStatusJSON(code, apiError{Msg: msg, Code: code, Status: status})
}
```

- 不要定义 `Response{Code, Msg, Data}` 通用包装
- 无返回内容用 `c.Status(http.StatusNoContent)`，不要 `c.JSON(200, "success")`
- 单个字段返回 `c.JSON(200, gin.H{"count": n})`

## 三、错误映射

```go
var (
    ErrNotFound     = errors.New("not found")
    ErrConflict     = errors.New("conflict")
    ErrUnauthorized = errors.New("unauthorized")
)

type BizError struct {
    Code   int
    Status string
    Msg    string
}

func (e *BizError) Error() string { return e.Msg }

func respondErr(c *gin.Context, err error) {
    var be *BizError
    if errors.As(err, &be) {
        respondError(c, be.Code, be.Status, be.Msg)
        return
    }
    switch {
    case errors.Is(err, ErrNotFound):
        respondError(c, 404, "RESOURCE_NOT_EXIST", "资源不存在")
    case errors.Is(err, ErrConflict):
        respondError(c, 409, "DATA_CONFLICT", "数据冲突")
    default:
        // 不要把内部错误原文返回给客户端
        log.Printf("unhandled error: %v", err)
        respondError(c, 500, "INTERNAL_ERROR", "服务内部错误")
    }
}
```

`401` / `403` 允许由中间件直接 `AbortWithStatus`，不走三字段（S3 例外）。

## 四、分页

```go
type PageQuery struct {
    PageIndex int `form:"pageIndex"`
    PageSize  int `form:"pageSize"`
}

func (q *PageQuery) Normalize() {
    if q.PageIndex < 1 { q.PageIndex = 1 }
    if q.PageSize < 1 { q.PageSize = 20 }
    if q.PageSize > 200 { q.PageSize = 200 }
}

type PageResult[T any] struct {
    PageIndex  int   `json:"pageIndex"`
    PageSize   int   `json:"pageSize"`
    TotalCount int64 `json:"totalCount"`
    TotalPage  int   `json:"totalPage"`
    Data       []T   `json:"data"`
}

func NewPageResult[T any] (q PageQuery, total int64, data []T) PageResult[T] {
    totalPage := 0
    if q.PageSize > 0 { totalPage = int((total + int64(q.PageSize) - 1) / int64(q.PageSize)) }
    if data == nil { data = []T{} }   // 必须给空数组，不能是 null
    return PageResult[T]{q.PageIndex, q.PageSize, total, totalPage, data}
}
```

`data` 为 nil 时 JSON 会输出 `null`，前端 `forEach` 直接崩。一定要初始化为 `[]T{}`。

`TotalCount == 0` 时直接返回，不再查列表（Q4）。

## 五、UUID ↔ binary(16)

用 `github.com/google/uuid` + 自定义 `[16]byte` 类型，实现 `driver.Valuer` 与 `sql.Scanner`：

```go
type UUID [16]byte

func NewUUIDv7() (UUID, error) {
    u, err := uuid.NewV7()          // google/uuid v1.6.0+
    if err != nil { return UUID{}, err }
    return UUID(u), nil
}

func ParseUUID(s string) (UUID, error) {
    u, err := uuid.Parse(s)
    if err != nil { return UUID{}, err }
    return UUID(u), nil
}

func (id UUID) String() string { return uuid.UUID(id).String() }

func (id UUID) MarshalJSON() ([]byte, error) {
    return []byte(`"` + id.String() + `"`), nil
}

func (id *UUID) UnmarshalJSON(b []byte) error {
    s := strings.Trim(string(b), `"`)
    if s == "" || s == "null" { return nil }
    v, err := ParseUUID(s)
    if err != nil { return err }
    *id = v
    return nil
}

// 写入：给 MySQL binary(16)
func (id UUID) Value() (driver.Value, error) { return id[:], nil }

// 读取：从 binary(16)
func (id *UUID) Scan(src any) error {
    switch v := src.(type) {
    case nil:
        return nil
    case []byte:
        if len(v) != 16 { return fmt.Errorf("invalid uuid length: %d", len(v)) }
        copy(id[:], v)
        return nil
    case string:
        p, err := ParseUUID(v)
        if err != nil { return err }
        *id = p
        return nil
    }
    return fmt.Errorf("cannot scan %T into UUID", src)
}
```

`Value()` 返回 `id[:]` 是 `[]byte`，驱动会写成 `binary(16)`。查询条件直接传 `UUID` 值，驱动走 `Valuer`，不要在 SQL 里拼十六进制字符串。

手工 SQL 需要函数时：`UUID_TO_BIN(?, 0)` 写入、`BIN_TO_UUID(id)` 读取，v7 时 swap 必须为 0。

## 六、JSON 与时间

- 时间字段**对外只输出 UTC 毫秒整数**（`int64` + `time.Now().UnixMilli()`），不要用 `time.Time` 直接序列化（默认 RFC3339 字符串，前端解析还要再猜时区）。细则见 `time-money.md` T1-T4
- 空切片初始化成 `[]T{}`，避免 `null`
- 金额字段用 `int64` 存**最小货币单位整数**（CNY=分），配 `currency` 字段；禁止 `float64`，也不需要引 decimal 库。细则见 `time-money.md` M1-M4
- `binding:"required"` 校验失败时，Gin 返回的 400 体不是三字段结构，需要自定义 `ShouldBind` 的错误处理，统一改成 `PARAM_INVALID`

## 七、数据库访问要点

- `database/sql` 或 `sqlx` + 占位符 `?`，**永远不要 `fmt.Sprintf` 拼 SQL**
- `is_deleted = 0` 与 `tenant_id = ?` 写进每个业务查询
- 事务用 `sql.Tx` 显式传递，不要在仓储层内部 `Begin` 后不提交
- 连接池设置 `SetMaxOpenConns`、`SetMaxIdleConns`、`SetConnMaxLifetime`，默认无限会打爆 MySQL

## 八、中间件配置：连接信息走环境变量

变量名与 Java 服务同一套（契约见 `config-middleware.md`），Go 侧用 `os.Getenv` 读，空值回落默认值。下列凭据是演示值，接入项目时必须替换，生产环境必须通过环境变量覆盖：

```go
func envOr(key, def string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return def
}

host := envOr("RABBITMQ_HOST", "rabbitmq")
port := envOr("RABBITMQ_AMQP_PORT", "5672")
user := envOr("RABBITMQ_USERNAME", "admin")
pass := envOr("RABBITMQ_PASSWORD", "demo_password_change_me")
```

- 端口转数值时用 `strconv.Atoi`，失败要有明确错误，不要静默用 0
- 禁止在代码里写死 host、账号、密码；用不到的中间件不读对应变量
- 用 viper 的项目走 `AutomaticEnv()` + `SetEnvKeyReplacer(strings.NewReplacer(".", "_"))`，键名与变量名按同一套约定映射，不要另起一套

## 自检清单

1. 有 `Response{Code, Msg, Data}` 包装吗？
2. 用了 `:id` 路径变量传业务 ID 吗？
3. 错误响应是三字段吗？内部错误原文泄露了吗？
4. 分页 `data` 可能是 `null` 吗？
5. UUID 用 `uuid.NewRandom()`（v4）吗？改 `NewV7`
6. `Value()` / `Scan()` 都实现了吗？
7. SQL 有字符串拼接吗？
8. 中间件连接信息走 `os.Getenv` 了吗？有写死的地址或密码吗？
