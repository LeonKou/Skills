# 数据库建表与命名规范

**这份管什么**：表名、字段名、字段类型、必备字段、主键策略、常用字段词典。
**何时必须读**：建表、加字段、改类型、给表或字段起名、审查 DDL。
**不含**：索引与 SQL（见 `database-index-sql.md`）。

## 适用范围

只约束 **MySQL 8.0 关系型业务库**（元数据、配置、账号、设备档案等 OLTP 场景）。
设备属性上报这类时序数据不适用本规范——OLTP 规则硬套时序表会得出错误结论（例如"单表超 500 万就分表"对按天分区的时序表毫无意义）。时序规范另立。

## 命名首要原则：无歧义

这条压过简洁性，是下面所有命名规则的上位原则。

> **字段名脱离表名单独看，必须能唯一理解它的含义。**

| 禁止单独使用 | 改为 |
|---|---|
| `status` | `device_status`、`order_status` |
| `type` | `device_type`、`alarm_type` |
| `name` / `code` | `device_name`、`device_code` |
| `data` / `info` / `value` / `flag` | `raw_payload`、`runtime_value`、`is_enabled` |
| `url` / `icon` / `config` | `avatar_url`、`menu_icon`、`device_config` |
| `addr` / `pwd` / `qty` / `amt` / `tel` | 禁止缩写，一律全称 |

**白名单**（语义全局唯一，允许不带前缀）：`id`、`tenant_id`、`create_time`、`update_time`、`create_by`、`update_by`、`is_deleted`、`version`、`remark`。

白名单之外出现泛化名，一律带域前缀。

## T 系列：建表规则

| 编号 | 规则 |
|---|---|
| T1 | 表名、字段名只用小写字母、数字、下划线；**禁止数字开头**；禁止两个下划线中间只有数字（`a_1_b` 不合规） |
| T2 | 表名用**单数**不用复数（`device` 而非 `devices`）；禁用保留字：`desc`、`range`、`match`、`delayed`、`order`、`group`、`key`、`index`、`status`（`status` 见命名原则，需带前缀） |
| T3 | 布尔字段必须 `is_xxx` 命名，类型 `tinyint unsigned`，**1 表示是，0 表示否**；禁止用 `char(1)` 存 `Y/N` |
| T4 | 非负数字段必须 `unsigned` |
| T5 | 金额、单价、比率用 **`bigint` 整数**：金额=对应币种最小单位（CNY 分）、比率=整数+基数注释。**禁止 `decimal` / `numeric` / `float` / `double` / `int`**（细则见 `time-money.md`） |
| T6 | 长度几乎相等的字符串用 `char`（如 UUID、哈希、固定编码） |
| T7 | `varchar` 长度不超过 5000；超长内容拆 `text` 到独立扩展表，用主键关联，不在主表放 `text` |
| T8 | 每表必备：`id` + `create_time` + `update_time`，时间字段类型 **`bigint`（UTC 毫秒时间戳）**；日期字段也使用 `bigint` 毫秒，日期输入锚点由业务契约明确 |
| T9 | 索引命名：主键 `pk_字段名`、唯一 `uk_字段名`、普通 `idx_字段名`（组合索引取首字段或缩写语义） |
| T10 | 库名与应用/服务名一致；业务表名必须使用统一规划的「业务前缀_实体」（如 `account_user`、`billing_invoice`）。项目维护前缀登记表，登记业务归属、负责人及合库目标；同业务统一前缀，不同业务前缀不得冲突；迁移、ORM、SQL 同步使用，不自行猜测缩写 |
| T11 | 字段含义、状态枚举值必须写进 `COMMENT`；状态值追加时同步更新注释 |
| T12 | 允许适度冗余换性能，但冗余字段不得频繁修改、不得是超长 `varchar` / `text` |
| T13 | 单表预估超 500 万行或 2GB 才考虑分库分表；三年内达不到就不要提前分 |

### T8 的进一步要求

`` `create_time` bigint NOT NULL COMMENT '创建时间 UTC毫秒' ``、`` `update_time` bigint NOT NULL COMMENT '更新时间 UTC毫秒' ``。

**不要用 `datetime(3)`**：它是"看起来像时间的字符串"，读写会话时区、跨库迁移、ORM 序列化都会悄悄改语义。存 UTC 毫秒后服务端只剩整数比较，时区只在客户端渲染那一刻处理一次。毫秒是必须的：秒级精度在批量写入时会出现大量相同时间，无法用于排序或增量同步。

## 主键：UUID

| 项 | 约定 | 理由 |
|---|---|---|
| 生成方式 | **应用层**生成 UUIDv7 | 插入前即知 ID，跨库跨服务一致；不依赖数据库函数 |
| 版本 | **UUIDv7**（时间有序） | v4 纯随机会导致 InnoDB 聚簇索引频繁页分裂、写放大 |
| 存储类型 | **`binary(16)`** | 16 字节 vs `char(36)` 的 36 字节；每个二级索引都少背 20 字节 |
| 转换位置 | 数据访问层统一 `uuid ↔ bytes16` | 业务层只见标准 UUID 字符串，不感知存储形态 |
| 写入 | `UUID_TO_BIN(?, 0)` | **v7 不要传 swap=1**，swap 是给 v1 重排时间位的，对 v7 会打乱顺序 |
| 查询 | `BIN_TO_UUID(id)` | 排查问题时人能看懂 |
| 引用字段 | 所有 `xxx_id` 同为 `binary(16)` | join 字段类型必须绝对一致，否则索引失效 |

`char(36)` 仅作为**外部接口与日志**的表示形态，不用于落库。各语言的转换实现见 `lang-java.md` / `lang-go.md` / `lang-node.md` / `lang-python.md`。

## 字段词典

### A. 基础必备与按业务启用的治理字段

每表强制必备字段以 T8 的三个字段为准。以下 create_by、update_by、is_deleted、version 按业务治理需要明确启用；tenant_id 在多租户表必备，不要求单租户表虚设租户。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | binary(16) | 主键，UUIDv7 |
| `create_time` | bigint | 创建时间，**UTC 毫秒时间戳**（见 `time-money.md` T1/T2） |
| `update_time` | bigint | 更新时间，**UTC 毫秒时间戳** |
| `create_by` | binary(16) | 创建人 `user_id`；系统任务写全零 |
| `update_by` | binary(16) | 修改人 `user_id` |
| `is_deleted` | tinyint unsigned | 逻辑删除，默认 0 |
| `tenant_id` | binary(16) | 租户隔离，多租户表必备 |
| `version` | int unsigned | 乐观锁，默认 0 |

### B. 租户与组织

| 字段 | 类型 | 说明 |
|---|---|---|
| `tenant_id` / `tenant_name` / `tenant_code` | binary(16) / varchar(64) / varchar(64) | 租户标识、名称、编码 |
| `org_id` / `org_name` | binary(16) / varchar(64) | 组织 |
| `dept_id` / `dept_name` | binary(16) / varchar(64) | 部门 |
| `parent_id` | binary(16) | 上级节点，树形结构统一用它，不用 `pid` |

### C. 用户与账号

| 字段 | 类型 | 说明 |
|---|---|---|
| `user_id` | binary(16) | 用户主键引用 |
| `user_name` | varchar(64) | **登录账号**，唯一 |
| `nickname` | varchar(64) | 昵称/显示名 |
| `real_name` | varchar(64) | 真实姓名 |
| `password_hash` | varchar(255) | 密码哈希。**禁止命名 `password`**，避免被误存明文 |
| `email` | varchar(128) | 邮箱 |
| `mobile` | varchar(20) | 手机号，统一 `mobile` 不用 `phone` |
| `avatar` | varchar(255) | 头像地址 |
| `gender` | tinyint unsigned | 0 未知、1 男、2 女 |
| `birthday` | bigint | 生日的 UTC 毫秒表示，具体日期锚点由业务契约明确 |
| `id_card` | varchar(64) | 证件号 |
| `locale` | varchar(16) | 语言，如 `zh-CN` / `en-US` / `ar-SA` |
| `timezone` | varchar(64) | 时区 |
| `last_login_time` / `last_login_ip` | bigint / varchar(45) | 最后登录时间（UTC 毫秒）/IP（45 兼容 IPv6） |

### D. 业务通用

| 字段 | 类型 | 说明 |
|---|---|---|
| `{实体}_status` | tinyint 或 varchar(32) | 业务状态，枚举值必须写注释 |
| `{实体}_type` | varchar(32) | 分类，不用裸 `type` |
| `{实体}_code` | varchar(64) | 业务编码，通常唯一 |
| `{实体}_name` | varchar(128) | 名称 |
| `description` | varchar(500) | 描述 |
| `remark` | varchar(500) | 备注 |
| `sort_order` | int | 排序，不用 `sort`（MySQL 函数名） |
| `start_time` / `end_time` / `expire_time` | bigint | 生效、失效时间（UTC 毫秒） |
| `{实体}_amount` | bigint | 金额，**最小货币单位整数**（CNY=分），单位写进 COMMENT |
| `{实体}_price` | bigint | 单价，**最小货币单位整数**（CNY=分） |
| `{实体}_count` | int unsigned | 数量 |
| `currency` | char(3) | 币种 ISO 4217（`CNY`/`USD`）；单币种系统在表 COMMENT 声明即可 |
| `{实体}_rate` | bigint | 比率，整数 + 基数注释（如「万分比」），不用小数 |
| `avatar_url` / `menu_icon` / `theme_color` | varchar(255) / varchar(64) / varchar(32) | 资源属性 |
| `device_config` / `extra_data` | json | 扩展配置 |
| `address` | varchar(255) | 地址全串；需结构化时用 `province` / `city` / `district` / `address_detail` |

## 后缀构成规则

| 后缀/前缀 | 含义 | 示例 |
|---|---|---|
| `{实体}_id` | 外键引用，类型与被引用主键一致 | `device_id` |
| `is_` | 布尔 | `is_online`、`is_enabled` |
| `_time` | **时刻**，类型 `bigint`，UTC 毫秒时间戳 | `create_time`、`expire_time` |
| `_date` | 日期，类型 `bigint`，UTC 毫秒；锚点须明确 | `report_date`、`birthday` |
| `_count` | 数量 | `point_count` |
| `_amount` / `_price` | 金额 / 单价，类型 `bigint`，最小货币单位整数 | `order_amount` |
| `_name` / `_code` / `_type` / `_status` | 名称 / 编码 / 类型 / 状态 | `device_code` |

## 自检清单

1. 表名单数、全小写、不是保留字？
2. T8 三个必备字段齐了吗？多租户表有 tenant_id 吗？治理字段已按业务明确吗？业务表前缀已登记且合库不冲突吗？
3. 有没有白名单外的泛化名（`status`、`type`、`name`、`data`、`value`）？
4. 布尔字段 `is_` 前缀 + `tinyint unsigned`？
5. 时间字段是 `bigint` 毫秒吗（无 `datetime`/`timestamp`/`CURRENT_TIMESTAMP`）？
6. 金额字段是 `bigint` 最小单位整数吗（无 `decimal`/`float`/`int`），单位与币种写进注释了吗？
7. 主键和所有 `xxx_id` 都是 `binary(16)`？
8. 状态字段的枚举值写进 `COMMENT` 了吗？
9. 有超长 `text` 放在主表吗？有就拆出去。
