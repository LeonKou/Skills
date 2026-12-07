# Java / Spring Boot 落地写法

**这份管什么**：把主规范（路由、响应、数据库）翻译成 Spring Boot 的实际写法。
**何时读**：识别到 `pom.xml` / `build.gradle` / `*.java` 时，与主规范一起加载。
**不覆盖主规范**：规则编号与判定标准仍以 `api-routing.md`、`api-response.md`、`database-*.md` 为准，本文件只给实现形态。

## 一、路由

```java
@RestController
@RequestMapping("/api/asset/catalog/v1/device")
public class DeviceController {

    // GET /api/asset/catalog/v1/device/detail?id=xxx   → R1 + M4
    @GetMapping("/detail")
    public DeviceVO detail(@RequestParam("id") String id) { ... }

    // GET .../device/list?pageIndex=1&pageSize=20                  → M5 + S4
    @GetMapping("/list")
    public PageResultDTO<DeviceVO> list(DeviceQuery query) { ... }

    // POST .../device                                              → M3 创建
    @PostMapping
    public DeviceVO create(@RequestBody @Valid DeviceCreateDTO dto) { ... }

    // PATCH .../device                                             → M3 部分更新
    @PatchMapping
    public DeviceVO patch(@RequestBody @Valid DevicePatchDTO dto) { ... }

    // DELETE .../device?id=xxx  或  .../device?ids=a,b,c           → M5
    @DeleteMapping
    public void delete(@RequestParam("id") String id) { ... }
}
```

要点：

- `@RequestMapping` 上只写服务前缀 + module + 版本 + controller，**不写 action**；action 落在方法级注解上
- 方法级路径**不加谓词**（`/add`、`/getList` 都不行）；`/detail`、`/list` 合法
- 查询与公共业务参数使用 `@RequestParam`（query）；禁止 `@PathVariable`，无实例标识例外
- 删除接口返回 `void` 或 `ResponseEntity.noContent()`，不要返回 `"success"`

## 二、响应：成功不包装

```java
// 对：直接返回业务对象，Spring 序列化后就是裸 JSON
@GetMapping("/detail")
public DeviceVO detail(@RequestParam("id") String id) {
    return deviceService.get(id);
}

// 错：多包一层
@GetMapping("/detail")
public Result<DeviceVO> detail(@RequestParam("id") String id) {
    return Result.success(deviceService.get(id));
}
```

- **删掉项目里的 `Result` / `AjaxResult` / `R<T>` 统一返回类**（新增代码不得使用）
- 单个字段返回用 `Map.of("count", n)` 或专用 VO，不要返回裸 `long`
- 无返回内容：返回 `void`，或显式 `ResponseEntity.noContent().build()`（204）

## 三、异常：统一三字段

```java
public class BizException extends RuntimeException {
    private final int code;        // 与 HTTP 状态码一致
    private final String status;   // DEVICE_NOT_EXIST

    public BizException(int code, String status, String msg) {
        super(msg);
        this.code = code;
        this.status = status;
    }
    public int getCode() { return code; }
    public String getStatus() { return status; }
}
```

```java
@RestControllerAdvice
public class GlobalExceptionHandler {

    @ExceptionHandler(BizException.class)
    public ResponseEntity<Map<String, Object>> handleBiz(BizException e) {
        return ResponseEntity.status(e.getCode())
                .body(Map.of("msg", e.getMessage(), "code", e.getCode(), "status", e.getStatus()));
    }

    @ExceptionHandler(MethodArgumentNotValidException.class)
    public ResponseEntity<Map<String, Object>> handleValid(MethodArgumentNotValidException e) {
        String msg = e.getBindingResult().getFieldErrors().stream()
                .map(f -> f.getField() + " " + f.getDefaultMessage())
                .collect(Collectors.joining("; "));
        return ResponseEntity.badRequest()
                .body(Map.of("msg", msg, "code", 400, "status", "PARAM_INVALID"));
    }

    @ExceptionHandler(Exception.class)
    public ResponseEntity<Map<String, Object>> handleOther(Exception e) {
        return ResponseEntity.internalServerError()
                .body(Map.of("msg", "服务内部错误", "code", 500, "status", "INTERNAL_ERROR"));
    }
}
```

三条注意：

1. `Map.of` 不接受 null 值。`e.getMessage()` 可能为 null，用 `String.valueOf(...)` 或 `Objects.toString(e.getMessage(), "")`。
2. `401` / `403` 交给 Spring Security 的 `AuthenticationEntryPoint` / `AccessDeniedHandler`，允许不走三字段（S3）。
3. 不要让 `@ExceptionHandler(Exception.class)` 把 `BizException` 吞掉——按最具体类型优先匹配，Spring 会选最匹配的处理器。

## 四、分页

```java
public class PageResultDTO<T> {
    private long pageIndex;
    private long pageSize;
    private long totalCount;
    private long totalPage;
    private List<T> data;

    public static <T> PageResultDTO<T> of(long pageIndex, long pageSize, long totalCount, List<T> data) {
        PageResultDTO<T> r = new PageResultDTO<>();
        r.pageIndex = pageIndex;
        r.pageSize = pageSize;
        r.totalCount = totalCount;
        r.totalPage = pageSize <= 0 ? 0 : (totalCount + pageSize - 1) / pageSize;
        r.data = data == null ? Collections.emptyList() : data;
        return r;
    }
}
```

四个计数字段是 `long`，**不要改成 String**（S4 要求数值类型）。`pageSize` 上限 200，在被调用的 Service 入口截断：

```java
int size = Math.min(Math.max(query.getPageSize(), 1), 200);
int index = Math.max(query.getPageIndex(), 1);
```

`totalCount == 0` 时直接返回空页，不再查列表（Q4）。

## 五、UUID ↔ binary(16)

主键在库里是 `binary(16)`，在 Java 里走 `UUID`，在 JSON 里走标准字符串。用一个 TypeHandler 桥接：

```java
@MappedTypes(UUID.class)
public class UuidBinaryTypeHandler extends BaseTypeHandler<UUID> {

    @Override
    public void setNonNullParameter(PreparedStatement ps, int i, UUID parameter, JdbcType jdbcType)
            throws SQLException {
        ByteBuffer bb = ByteBuffer.allocate(16);
        bb.putLong(parameter.getMostSignificantBits());
        bb.putLong(parameter.getLeastSignificantBits());
        ps.setBytes(i, bb.array());
    }

    @Override
    public UUID getNullableResult(ResultSet rs, String columnName) throws SQLException {
        return toUuid(rs.getBytes(columnName));
    }

    @Override
    public UUID getNullableResult(ResultSet rs, int columnIndex) throws SQLException {
        return toUuid(rs.getBytes(columnIndex));
    }

    @Override
    public UUID getNullableResult(CallableStatement cs, int columnIndex) throws SQLException {
        return toUuid(cs.getBytes(columnIndex));
    }

    private UUID toUuid(byte[] bytes) {
        if (bytes == null || bytes.length != 16) return null;
        ByteBuffer bb = ByteBuffer.wrap(bytes);
        return new UUID(bb.getLong(), bb.getLong());
    }
}
```

注册：`mybatis.type-handlers-package=com.xxx.mybatis.handler`。

生成 UUIDv7（Java 无内置实现，用 `com.fasterxml.uuid:java-uuid-generator` 3.x 以上）：

```java
private static final TimeBasedEpochGenerator UUID_V7 = Generators.timeBasedEpochGenerator();
UUID id = UUID_V7.generate();
```

不要用 `UUID.randomUUID()`（v4）做主键——随机写入会让 InnoDB 聚簇索引频繁页分裂。

手工 SQL 里需要转换时用 `UUID_TO_BIN(?, 0)` / `BIN_TO_UUID(id)`，**v7 时 swap 参数必须是 0**。

## 六、JSON 与序列化

```properties
# 时间统一输出 UTC 毫秒整数（number），不要输出格式化字符串
spring.jackson.serialization.write-dates-as-timestamps=true
# 不要再配 date-format / time-zone：服务端不做时区换算，时区只在客户端渲染时处理
# 不返回 null 字段（前端少写判空）
spring.jackson.default-property-inclusion=non_null
```

`default-property-inclusion=non_null` 有个副作用：前端的 `"field": null` 判断会失效。如果前端依赖该字段存在，改用 `@JsonInclude(JsonInclude.Include.ALWAYS)` 单独标注。

## 七、MyBatis 要点

- `#{}` 传参，禁止 `${}`（SQL 注入）
- 不写"大而全"的更新方法（`updateByPrimaryKeySelective` 传整个实体），按业务语义分方法
- `@Transactional` 只加在必要的写操作上，不要在 Controller 上加
- 逻辑删除统一在 SQL 里带 `is_deleted = 0`，或用 `@TableLogic`（MyBatis-Plus）
- 布尔属性不加 `is` 前缀（`private Boolean online;`），数据库字段是 `is_online`，在 `resultMap` 里映射

## 八、中间件配置：连接信息走环境变量

契约在 `config-middleware.md`（变量名跨语言统一），这里只写 Spring Boot 的落地形态。

**application.yml 里用 `${VAR:默认值}` 占位**，不配任何变量也能以默认值启动。下列凭据均为演示值，接入项目时按实际环境替换，生产环境必须通过环境变量覆盖：

```yaml
spring:
  datasource:
    # 数据源名 = 类型前缀_库名，全局唯一；多库按同格式加块，共用 DB_* 变量
    pg_device:
      driverClassName: ${DB_DRIVER_CLASS_NAME:org.postgresql.Driver}
      jdbcUrl: jdbc:${DB_TYPE:postgresql}://${DB_ENDPOINT:postgres:5432}/device?useSSL=false&Schema=admin
      username: ${DB_USERNAME:postgres}
      password: ${DB_PASSWORD:demo_password_change_me}
  redis:
    cache:
      host: ${REDIS_HOST:redis}
      port: ${REDIS_TCP_PORT:6379}
      password: ${REDIS_PASSWORD:demo_password_change_me}
```

**达梦用 profile 覆盖**（URL 结构与 PG 差异大，不套同一模板）：`application-dameng.yml` 只放关系型数据库数据源，数据源名必须与主配置一致才能覆盖到同一个数据源；部署时设 `SPRING_PROFILES_ACTIVE=dameng` 激活。变量仍用 `DB_*`，驱动换 `dm.jdbc.driver.DmDriver`。

**代码里禁止写死连接信息**。自定义数据源配置类、代理逻辑里出现字面量地址或密码，一律改为读配置：

```java
// 错：连接信息写死在代码里
@Bean
public DataSource deviceDataSource() {
    DriverManagerDataSource ds = new DriverManagerDataSource();
    ds.setUrl("jdbc:postgresql://postgres:5432/device");
    ds.setUsername("postgres");
    ds.setPassword("demo_password_change_me");
    return ds;
}

// 对：全部来自配置（yml 里已是 ${} 占位，这里只引用）
@Bean
@ConfigurationProperties("spring.datasource.pg_device")
public DataSource deviceDataSource() {
    return DataSourceBuilder.create().build();
}
```

**整改时把散落的引用一次找全**：JetCache 在 `jetcache.remote.default` 另配一套 Redis，各类缓存、任务调度、消息组件也可能有自己的一份。在整个配置文件里搜该中间件的所有连接字段，统一替换，不能只改 `spring.datasource` 下显眼的那处。

## 自检清单

1. Controller 里还有 `Result<T>` 包装吗？
2. 用了 `@PathVariable` 传业务 ID 吗？改 `@RequestParam`
3. 异常处理器返回的是三字段吗？`code` 与 HTTP 状态码一致吗？
4. 分页类四个计数是 `long` 吗？`pageSize` 截断到 200 了吗？
5. 主键用 `UUID.randomUUID()` 吗？改 v7
6. `binary(16)` 的 TypeHandler 注册了吗？
7. SQL 里有 `${}` 吗？
8. yml 和代码里有写死的中间件 host / 账号 / 密码吗？散落的配置节点（JetCache 等）都改了吗？
