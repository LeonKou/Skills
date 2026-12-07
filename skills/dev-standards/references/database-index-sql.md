# 数据库索引与 SQL 规范

**这份管什么**：建哪些索引、怎么写查询、分页怎么写、哪些写法会让索引失效。
**何时必须读**：加索引、写查询/更新/删除语句、写分页、写报表统计、审查 SQL 性能问题。
**不含**：表结构与字段命名（见 `database-schema.md`）。

## I 系列：索引

| 编号 | 规则 | 说明 |
|---|---|---|
| I1 | 业务上唯一的字段（含组合）必须建**唯一索引**，不靠应用层"先查再插"兜底 | 并发下先查再插必然产生重复数据 |
| I2 | 超过三张表禁止 `join`；join 字段类型必须完全一致，且**被关联字段必须有索引** | `binary(16)` 与 `varchar(36)` join 会全表扫 |
| I3 | `varchar` 建索引必须指定前缀长度，按实际区分度定（如 `idx_device_code(device_code(20))`） | 前缀过短区分度不够，过长浪费空间 |
| I4 | 页面搜索禁止左模糊 `%xx` 与全模糊 `%xx%` | 无法走索引；需要模糊搜索走搜索引擎 |
| I5 | `order by` 字段放在组合索引**最后一位** | 否则产生 filesort |
| I6 | 组合索引区分度最高的列放**最左**（最左前缀原则） | 顺序错则索引对后续查询不可用 |
| I7 | 大偏移分页必须改写：延迟关联或子查询定位起点 | `limit 100000,20` 会扫描并丢弃 10 万行 |
| I8 | 索引列上禁止函数运算与隐式类型转换 | `where date(create_time)='2026-10-21'` 直接失效 |
| I9 | 单表索引总数 ≤ 5（含主键） | 索引拖慢写入、占用内存 |
| I10 | 禁止冗余索引：已有 `(a,b)` 就不要单独建 `(a)` | 冗余索引只增加写放大 |
| I11 | 区分度低于 10% 的列（如性别、布尔状态）不单独建索引 | 优化器多半不会用，白占空间 |

### 大偏移分页的两种改法

```sql
-- 原始：越翻越慢
select id, device_name from device order by create_time desc limit 100000, 20;

-- 改法一：延迟关联（先只查主键）
select d.id, d.device_name
from device d
inner join (select id from device order by create_time desc limit 100000, 20) t on d.id = t.id;

-- 改法二：游标分页（记住上一页最后一条的排序值，最适合无限滚动）
select id, device_name from device
where create_time < :cursorTimeMs
order by create_time desc limit 20;
```

游标分页要求排序字段有索引且值唯一（不唯一时用「排序值 + id」做双字段游标）。

## Q 系列：SQL 写法

| 编号 | 规则 |
|---|---|
| Q1 | 统计行数用 `count(*)`，不用 `count(列名)`（会跳过 NULL）也不用 `count(常量)` |
| Q2 | 判断 NULL 用 `ISNULL(字段)` 或 `字段 IS NULL`；NULL 与任何值比较结果都是 NULL，`!= ''` 判断不出 NULL |
| Q3 | `sum()` 在全为 NULL 时返回 NULL，不是 0；取数后必须处理空值 |
| Q4 | 分页查询先查 `count`，为 0 直接返回空页，不再执行列表语句 |
| Q5 | **禁用外键与级联**，外键关系在应用层维护 |
| Q6 | 禁用存储过程、触发器承载业务逻辑 |
| Q7 | 数据订正必须先 `select` 确认影响范围，再执行 `update` / `delete`；且必须带 `where` |
| Q8 | `in` 集合控制在 1000 个以内，超出改临时表或分批 |
| Q9 | 不用 `TRUNCATE` 替代 `DELETE`（隐式提交、不触发触发器、无法回滚） |
| Q10 | 表别名按 `t1`、`t2`、`t3` 顺序使用，并带 `as` |
| Q11 | 禁止 `select *`，显式列出所需字段（避免索引覆盖失效、避免加字段后序列化错乱） |
| Q12 | `update` / `delete` 必须带 `where`，且尽量带 `tenant_id` 与 `is_deleted = 0` |
| Q13 | 批量写入单批不超过 500 行，超出分批提交 |
| Q14 | 禁止在业务代码里拼接 SQL 字符串，一律参数化绑定 |

### 逻辑删除对查询的连带影响

逻辑删除不会自动释放唯一键。不能仅用 `(device_code, is_deleted)`：同一编码第二次软删除仍会冲突。

- 可使用可空生成列：活跃行映射业务唯一值，已删除行映射 NULL，再对生成列建唯一索引；多租户时包含 tenant_id。MySQL 唯一索引允许多个 NULL。
- 或设计明确的删除归档标识／归档表策略，保证重复删除、恢复、并发及字段长度边界均有测试；不以时间戳拼接假定天然唯一。

只加 `is_deleted` 字段而不处理唯一索引，是这类设计最常见的漏洞。

## 索引失效的七种典型写法

| 写法 | 问题 | 改法 |
|---|---|---|
| `where date(create_time) = '2026-10-21'` | 列上函数运算 | `where create_time >= :startMs and create_time < :endMs`（绑定整数毫秒） |
| `where device_code = 12345`（列是 varchar） | 隐式类型转换 | 传字符串 `'12345'` |
| `where device_name like '%泵%'` | 全模糊 | 走搜索引擎，或改前缀匹配 |
| `where a = 1 or b = 2`（只有 a 有索引） | or 导致全表扫 | 拆成两条 union，或给 b 建索引 |
| `where tenant_id = ? and status = ?`（索引是 `(status, tenant_id)`） | 违反最左前缀 | 索引改为 `(tenant_id, status)` |
| `where id in (select ...)` 子查询返回大结果集 | 物化后无法用索引 | 改 join，或应用层分两步查 |
| `where is_deleted = 0` 但索引没带该列 | 回表过滤成本高 | 组合索引带上 `is_deleted` |

## 涉及多租户的额外要求

- 所有业务查询必须带 `tenant_id` 条件，无例外（含统计、导出、定时任务）
- `tenant_id` 放在组合索引最左
- 跨租户查询只允许出现在平台管理端，且必须显式标注并单独评审

## 自检清单

1. 新增的唯一业务字段，建唯一索引了吗？
2. join 了几张表？超过三张了吗？join 字段类型一致吗？
3. `order by` 的字段在组合索引最后吗？
4. 有 `%xx` 前缀模糊吗？
5. `where` 里对索引列做函数运算或类型转换了吗？
6. 大偏移分页改写了吗？
7. 单表索引数量超过 5 个了吗？有冗余索引吗？
8. `update` / `delete` 带 `where` 了吗？带 `tenant_id` 了吗？
9. 有 `select *` 吗？
10. SQL 是参数化绑定的吗？
