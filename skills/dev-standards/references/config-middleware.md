# 中间件环境变量配置规范

**这份管什么**：中间件（RabbitMQ、Redis、PostgreSQL、达梦、MinIO、TDengine）的连接信息怎么注入、环境变量叫什么、哪些必须走变量哪些允许写死。
**何时必须读**：写或改 `application.yml` 与 profile 配置、配数据源、写缓存/消息/对象存储客户端连接参数、在代码里读中间件连接信息、审查配置是否合规时。
**不含**：表结构与字段命名（见 `database-schema.md`）、接口与响应（见 `api-*.md`）。
本文件语言无关：变量名是跨语言契约，各语言的读数写法在 `lang-*.md`。

## 一、六条约定

### C1 连接信息一律环境变量注入，配置里用 `${环境变量名:默认值}` 占位

`${VAR:默认值}` 表示「优先读环境变量 VAR，未设置时用冒号后的默认值」。因此不配置任何环境变量时，服务仍能以默认值启动——本地起服务和线上注入变量走的是同一份配置，不存在"本地专用配置"。本文出现的账号、密码和密钥默认值都是**演示配置**，只用于说明变量回落机制；接入项目时必须按实际环境替换，生产环境必须由部署侧通过环境变量注入，禁止直接沿用演示值。

### C2 严禁写死 host、用户名、密码

`application.yml` 和 Java 代码里都不允许出现字面量的中间件地址与凭据。这一条没有存量豁免：新写的要合规，整改旧的也要改。

### C3 变量按需覆盖、互相独立

针对某个中间件，只需传要变更的变量即可（例如只传 `REDIS_PASSWORD`），未传入的变量回落默认值。不要求一次性传齐一套。

### C4 全局变量与服务私有变量分开

| 类别 | 内容 | 怎么配 |
|---|---|---|
| 全局变量 | 各中间件的 HOST / PORT / USERNAME / PASSWORD / ENDPOINT | 各服务取值一致，由部署侧统一注入 |
| 服务私有项 | 库名、schema、bucket、连接名 | 各服务不同，直接写在各自配置的 URL 或字段里，不走环境变量 |

拆分的理由：部署环境（开发/测试/生产）变的是地址与凭据；业务选哪个库、哪个 bucket 是服务自己的决定，和环境无关。把业务参数也塞进环境变量，只会得到一张没人敢统一改的变量表。

### C5 关系库数据源命名 = 类型前缀_库名，全局唯一

如 `pg_device`。一个服务有多个库时，按同一格式再加数据源块：只改数据源名和 URL 里的库名，账号密码驱动共用同一套 `DB_*` 变量。TDengine 是实例级数据源，直接用实例名，不带库名后缀。

### C6 旧命名统一替换为 `DB_*`

历史配置里的 `PG_DB_ENDPOINT`、`PG_DB_USER_NAME`、`PG_DB_PWD` 等命名，一律换成 `DB_ENDPOINT`、`DB_USERNAME`、`DB_PASSWORD`。变量名是跨语言契约，不能让每门语言各认一套旧名。

## 二、变量清单

TDengine 按需使用 `TDENGINE_*`；Redis 缓存与持久化分别用 `REDIS_*` 与 `REDIS_PRST_*`。不预设行业专用实例；服务用到哪个实例才配哪套。

| 中间件 | 变量 | 默认值 |
|---|---|---|
| TDengine | `TDENGINE_HOST` | tdengine |
| | `TDENGINE_HTTP_PORT` | 6041（taosAdapter REST 端口） |
| | `TDENGINE_USERNAME` | root |
| | `TDENGINE_PASSWORD` | demo_password_change_me |
| 关系库（PostgreSQL 与达梦共用一套） | `DB_ENDPOINT` | PostgreSQL：`postgres:5432`；达梦：`dm:5236` |
| | `DB_USERNAME` | PostgreSQL：`postgres`；达梦：`SYSDBA` |
| | `DB_PASSWORD` | PostgreSQL：`demo_password_change_me`；达梦：`demo_password_change_me` |
| | `DB_DRIVER_CLASS_NAME` | PostgreSQL：`org.postgresql.Driver`；达梦：`dm.jdbc.driver.DmDriver` |
| | `DB_LOGIN_MODE`（达梦专有，PostgreSQL 不涉及） | 0 |
| RabbitMQ | `RABBITMQ_HOST` | rabbitmq |
| | `RABBITMQ_AMQP_PORT` | 5672 |
| | `RABBITMQ_MANAGEMENT_PORT`（管理插件 Web UI 与 HTTP API，主机复用 `RABBITMQ_HOST`，协议头 `http://` 留在配置里） | 15672 |
| | `RABBITMQ_USERNAME` | admin |
| | `RABBITMQ_PASSWORD` | demo_password_change_me |
| | `RABBITMQ_VHOST` | / |
| Redis 缓存实例 | `REDIS_HOST` | redis |
| | `REDIS_TCP_PORT` | 6379 |
| | `REDIS_PASSWORD` | demo_password_change_me |
| Redis 持久化实例（独立实例） | `REDIS_PRST_HOST` | redis-prst |
| | `REDIS_PRST_TCP_PORT` | 6379 |
| | `REDIS_PRST_PASSWORD` | demo_password_change_me |
| MinIO | `MINIO_ENDPOINT`（协议://地址:端口整体） | http://minio:9000 |
| | `MINIO_FILEHOST`（协议://地址:端口整体） | http://minio:9000 |
| | `MINIO_ACCESS_KEY` | admin |
| | `MINIO_SECRET_KEY` | demo_password_change_me |

两个端口不要互相替代：`RABBITMQ_AMQP_PORT` 是 AMQP 协议端，`RABBITMQ_MANAGEMENT_PORT` 是管理端，只有调用管理 API 或暴露控制台的服务才配后者。

`RABBITMQ_VHOST` 是服务私有项：可以用 `${RABBITMQ_VHOST:/}`，也可以直接写字面量，各服务自己定，不强制。

库名、schema、bucket 是服务私有项，各服务不同，**不在上表内**，直接写在各自配置的 URL 或字段中。`DB_*` 里 PostgreSQL 与达梦默认值不同，是因为达梦通过 profile 覆盖（见下），两套环境各自取对应默认值。

## 三、Spring Boot 配置写法

在 `application.yml` 里把中间件相关的值改成 `${环境变量:默认值}`。下面只摘录中间件连接片段，业务与框架配置照常保留：

```yaml
spring:
  datasource:
    tdengine:
      jdbc-url: jdbc:TAOS-RS://${TDENGINE_HOST:tdengine}:${TDENGINE_HTTP_PORT:6041}?timezone=UTC&charset=utf-8&httpConnectTimeout=600000&httpSocketTimeout=600000
      username: ${TDENGINE_USERNAME:root}
      password: ${TDENGINE_PASSWORD:demo_password_change_me}
    pg_device:
      driverClassName: ${DB_DRIVER_CLASS_NAME:org.postgresql.Driver}
      jdbcUrl: jdbc:${DB_TYPE:postgresql}://${DB_ENDPOINT:postgres:5432}/device?useSSL=false&Schema=admin
      username: ${DB_USERNAME:postgres}
      password: ${DB_PASSWORD:demo_password_change_me}
  rabbitmq:
    host: ${RABBITMQ_HOST:rabbitmq}
    port: ${RABBITMQ_AMQP_PORT:5672}
    username: ${RABBITMQ_USERNAME:admin}
    password: ${RABBITMQ_PASSWORD:demo_password_change_me}
    virtual-host: ${RABBITMQ_VHOST:/}
  redis:
    cache:
      host: ${REDIS_HOST:redis}
      port: ${REDIS_TCP_PORT:6379}
      password: ${REDIS_PASSWORD:demo_password_change_me}
    prst:
      host: ${REDIS_PRST_HOST:redis-prst}
      port: ${REDIS_PRST_TCP_PORT:6379}
      password: ${REDIS_PRST_PASSWORD:demo_password_change_me}
minio:
  endpoint: ${MINIO_ENDPOINT:http://minio:9000}
  fileHost: ${MINIO_FILEHOST:http://minio:9000}
  access-key: ${MINIO_ACCESS_KEY:admin}
  secret-key: ${MINIO_SECRET_KEY:demo_password_change_me}
  bucket: bems
```

TDengine 连接串里 host、port 走占位符，其余参数（时区、字符集、超时）原样保留。

### 达梦用 profile 覆盖，不套 PG 模板

达梦的连接 URL 结构和 PostgreSQL 差异较大（连接名 + 节点列表，还有 `loginMode`、`schema` 等专有参数），不适合和 PG 套同一个 URL 模板。做法是单独一个 `application-dameng.yml` 只放差异部分，靠 profile 机制叠加：

```yaml
# application-dameng.yml（只放关系型数据库数据源）
spring:
  datasource:
    # 数据源名必须与主配置一致（pg_device），才能覆盖同一个数据源
    pg_device:
      driverClassName: ${DB_DRIVER_CLASS_NAME:dm.jdbc.driver.DmDriver}
      # DB_ENDPOINT 单节点或集群节点均可（多节点逗号分隔），通过连接名 dmconn 引用
      jdbcUrl: jdbc:dm://dmconn?dmconn=(${DB_ENDPOINT:dm:5236})&loginMode=${DB_LOGIN_MODE:0}&schema=DEVICE
      username: ${DB_USERNAME:SYSDBA}
      password: ${DB_PASSWORD:demo_password_change_me}
```

- 默认只加载 `application.yml`；部署达梦环境设 `SPRING_PROFILES_ACTIVE=dameng`，在主配置基础上再加载 profile 文件，同名配置覆盖主配置。PG 环境不设该变量即可，切换不改主配置。
- 变量仍沿用统一的 `DB_*`，切到达梦时驱动为 `dm.jdbc.driver.DmDriver`。
- `DB_ENDPOINT` 把地址和端口合并成一个变量（格式 `ip:port`），而不是拆成独立的地址、端口两个变量，是为了适配达梦集群：集群下要传多个「地址:端口」节点（逗号分隔），单端口变量表达不了。PostgreSQL 沿用同一格式。
- `schema`（如 `DEVICE`）属服务私有，写死在 URL 中。

## 四、非 Java 服务怎么读

变量名全局统一，与语言、框架无关：Node、Go、Python 服务读同一套 `RABBITMQ_HOST`、`REDIS_PASSWORD`、`DB_ENDPOINT`，只是读数写法不同，同样遵循「优先读环境变量，未设置时用默认值」。具体写法见对应 `lang-node.md` / `lang-go.md` / `lang-python.md`。

## 五、容易漏的四个地方

1. **同一中间件的连接信息可能散落在多个配置节点**。不只是 `spring.datasource` / `spring.redis` / `spring.rabbitmq` 这些标准位置——一些框架/组件自己管理连接、单独写一份配置。例如 JetCache 在 `jetcache.remote.default` 里另配了一套 Redis 的 host / port / password；类似的还有各类缓存、任务调度、消息组件。整改时要在整个配置文件里把该中间件的所有引用都找出来统一替换，不能只改显眼的那一处。
2. **代码里也要查**。除 yml 外，务必检查自定义数据源配置类、代理逻辑里是否有写死的 host 或密码，一并改为从配置读取。
3. **旧命名要认得出**。`PG_DB_*` 这类历史命名和约定名长得不像，容易在整改时漏掉，按 C6 统一替换。
4. **用不到的中间件不要配**。每个服务只处理自己用到的中间件，用不到的不读对应变量，也不要在配置里留空块。

## 六、覆盖范围

- yml / yaml 配置：C1-C6 全部可机械检查（门禁规则 MW01-MW04，见 `scripts/rules.json`）。
- `.properties` 格式、Java/Node/Python/Go 代码里非 JDBC 形式的连接串（如 `amqp://`、`redis://`）：本文档约束，**不做机械检查**——测试代码和文档里有大量假地址，机械查必然误报。这类位置靠模式 B 审查时人工比对。
