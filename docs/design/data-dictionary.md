# 数据字典

数据库为 PostgreSQL。标注 `?` 的字段允许 SQL NULL，其余字段必填。内部编号使用 bigint identity。API 分页响应里的 `items`、基因别名和 accession 列表是从关系行聚合得到的 JSON 数组。

| 表 | 字段和类型 | 含义、来源与约束 |
|---|---|---|
| `species` | `taxon_id` int · `scientific_name` text · `common_name` text? | NCBI Taxon ID 为 PK，课程快照固定 9606。学名与俗名，NULL 表示未登记。 |
| `gene` | `id` bigint · `namespace` text · `source_id` text · `taxon_id` int · `symbol` text | PK id。命名空间＋稳定来源 ID 唯一。优先 HGNC 交叉引用，后备是具名 UniProt 记录的本地映射标识。符号可重复。物种 FK。 |
| `gene_alias` | `gene_id` bigint · `alias` text · `batch_id` bigint | 键为 gene_id＋alias。同一别名允许跨基因重名。来自 UniProt synonym 字段，批次指最近观察到该别名的快照。 |
| `protein` | `accession` text · `entry_name` text · `protein_name` text · `taxon_id` int · `batch_id` bigint | accession 为 PK，格式为 6 或 10 位大写字母数字。entry name 为候选键。名称保留 TSV 字段全值，物种和来源批次均为 FK。 |
| `gene_protein` | `gene_id` bigint · `accession` text · `mapping_rule` text · `batch_id` bigint | 两端键均为 FK，组成 PK。一条关系保存一类当前导入选择及最后观察批次。 |
| `go_term` | `go_id` text · `label` text · `aspect` text · `batch_id` bigint · `is_obsolete` bool | GO ID 为 PK。BP/CC/MF 枚举，布尔值源于 GO term API。由 batch_id 追至本体版本。 |
| `annotation` | `id` bigint · `source_key` text · `accession` text · `go_id` text | id 为 PK，source_key 唯一。优先 QuickGO ID，缺失时使用规范化证据指纹。两个 FK 表示蛋白质和术语。 |
| `annotation` | `relation` text? · `is_negative` bool · `evidence_code` text? · `eco_id` text? · `reference_id` text? · `assigned_by` text? · `evidence_date` date? | QuickGO 提供的角色、NOT 标志、证据类型、参考来源和日期。NULL 表示来源未提供，若证据代码缺失则统计为独立分组。 |
| `annotation` | `with_from` jsonb? · `extensions` jsonb? · `batch_id` bigint · `withdrawn_batch_id` bigint? | JSONB 保留来源中可变的证据上下文。batch_id 指当前证据体写入批次，撤回批次为空表示可查询。 |
| `annotation_revision` | `annotation_id` bigint · `changed_in_batch_id` bigint · `previous_batch_id` bigint · `change_kind` text · `previous_payload` jsonb | 首两项为 PK。记录已更新、撤回或恢复时的旧证据与旧批次。JSONB 是历史镜像。 |
| `import_batch` | `id` bigint · `fingerprint` text · `acquired_at` timestamptz · `imported_at` timestamptz | 指纹唯一，计算覆盖三个有效载荷文件。acquired_at 取清单的采集完成时间，imported_at 由 DB 记录。 |
| `import_batch` | `input_annotations` int · `inserted_annotations` int · `updated_annotations` int · `duplicate_annotations` int · `unchanged_annotations` int · `rejected_annotations` int · `withdrawn_annotations` int | 非负计数，单位条。输入对应新增、更新、重复、未变和拒绝之和。撤回来自上一份活跃数据，以独立指标记录。 |
| `import_source` | `batch_id` bigint · `name` text · `url` text · `version` text · `file_name` text · `sha256` text · `request_details` jsonb | 批次和来源名组成 PK，一份来源元信息一行。请求详情保存清单原结构。 |
| `import_rejection` | `id` bigint · `batch_id` bigint · `entity_type` text · `source_id` text? · `reason` text · `source_row` jsonb | 记录映射或注释无法导入的原因，保留原始行。source_id 为 NULL 表示来源缺少可追溯 ID。 |
| `app_user` | `id` bigint · `username` text · `password_hash` text | 用户名候选键，口令使用 Werkzeug scrypt 散列存储。 |
| `gene_set` | `id` bigint · `owner_id` bigint · `name` text · `description` text? · `created_at` timestamptz | PK id。同一维护者下名字唯一。没有填写说明时为 NULL。越权在 API 层拒绝。 |
| `gene_set_member` | `set_id` bigint · `gene_id` bigint · `added_at` timestamptz | 两个 FK 组成 PK。添加时间依赖完整组合键。集合删除时级联删除成员关系，基因保留。 |
| `schema_migration` | `version` text · `applied_at` timestamptz | 文件名为 PK，记录已执行的 DDL 版本。 |

## P01 附件

- [标识符映射表](identifier-map.tsv)记录 625 个 accession、当前基因来源 ID、可用别名及未映射条目。来源规则与具体映射来自数据库查询。
- 去重首先使用 QuickGO 行 ID。来源 ID 缺失时，SHA-256 覆盖 accession、GO ID、关系、NOT 标志、GO/ECO 证据代码、参考 ID、提供者、日期和上下文。来源 ID 相同时，字段值全同才合并。同一 ID 出现不同值时整批回滚。不同来源 ID 的证据分别保留，即使同一蛋白质、术语、证据代码和参考 ID 重复出现。
- 业务集合手工取 A = {MAPK1, PDK1}，B = {PDK1, PDPK1}。交集为 {PDK1}，并集为 {MAPK1, PDK1, PDPK1}，A − B 为 {MAPK1}，B − A 为 {PDPK1}。[原生 SQL 输出](../tests/verification-results.txt)和集成测试核对上述结果。
- `P28482` 在 GO:0004674 有 8 条直接正向证据。 `Q9Y6S9` 在 GO:0004672 有 3 条 NOT 与 0 条正向证据。`Q13670` 当前无证据。开放世界语义要求把注释缺失与显式否定区分开。

## 可视化补充关系

迁移 `003_visualization.sql` 在原目录之后应用。关系键均带批次，目录更新时，API 按当前批次匹配图谱。精确坐标为 1 起始闭区间，审计 JSON 只记录采集端点和来源属性。

| 表 | 主键与数据 | 坐标及完整性 |
|---|---|---|
| `atlas_snapshot` | `batch_id` 引用底库批次，记录指纹、时间、各源版本 | 每批最多一个图谱快照，导入时核对底库指纹和文件哈希。 |
| `atlas_chromosome` | `(batch_id, chromosome)` → `length_bp` | Ensembl 参考染色体长度。 |
| `gene_locus` | `(batch_id, gene_id)` → Ensembl ID、染色体、坐标、方向、带型、canonical transcript | `(batch_id, ensembl_id)` 唯一。基因 ID 和该批次染色体均为外键。 |
| `gene_exon` | `(batch_id, gene_id, ordinal)` → 起止 bp | 引用所在的基因区间。导入验证外显子落在基因范围。 |
| `protein_profile` | `(batch_id, accession)` → 长度和序列 SHA-256 | 引用现有目录。摘要用于结构与残基编号匹配。 |
| `protein_feature` | `(batch_id, accession, ordinal)` → 类别、起止 aa、说明、配体、证据 | 引用对应蛋白质档案。导入检查区域上界。 |
| `protein_model` | `(batch_id, accession)` → 本地预测模型 ID、版本、平均置信度、文件和来源 | 只保存与该档案匹配的主条目全长模型。PDB 从经过 SHA-256 校验的本地文件读取。 |
