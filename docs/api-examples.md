# REST API 示例

[OpenAPI 3.0](openapi.yaml) 描述 25 个方法—路径组合。所有路径相对同源入口 `/api/v1`。普通列表返回 `items`、`total`、`page`、`page_size`。正整数页从 1 开始，每页最多 100 条。内部基因编号以同一部署环境的查询结果为准。

## 公开读取

```bash
base=http://127.0.0.1:8080/api/v1
curl -fsS "$base/genes?q=PDK1&species=9606"
curl -fsS "$base/proteins/P28482/annotations?go=GO:0004674&page_size=2"
curl -fsS "$base/proteins/P28482/visualization"
curl -fsS --compressed "$base/proteins/P28482/structure" -o /tmp/P28482-model.pdb
curl -fsS "$base/proteins?go_all=GO:0004674,GO:0005524"
curl -fsS "$base/statistics?group=evidence&accession=P28482"
curl -fsS "$base/import-batches/1/rejections?entity_type=mapping"
```

PDK1 查询的节选响应如下。

```json
{
  "items": [
    {"id": 332, "symbol": "PDK1", "namespace": "HGNC", "source_id": "HGNC:8809", "aliases": ["PDHK1"], "accessions": ["Q15118"], "taxon_id": 9606},
    {"id": 31, "symbol": "PDPK1", "namespace": "HGNC", "source_id": "HGNC:8816", "aliases": ["PDK1"], "accessions": ["O15530"], "taxon_id": 9606}
  ],
  "total": 2,
  "page": 1,
  "page_size": 20
}
```

空结果使用 200 和空数组。注释方向缺省为全部，功能匹配默认仅直接正向。引用缺失使用 JSON null。批次与证据日期采用 ISO 格式。

图谱返回 `profile`、`model`、`features`、`loci` 和 `locations`。例如 P28482 的 149 位活性位点采用 UniProt 残基坐标，MAPK1 区间用 GRCh38 染色体坐标。细胞定位中的 cytosol 可用 `/proteins/P28482/annotations?go=GO:0005829&aspect=CC&polarity=positive` 核对 87 条证据。模型端点只提供随包归档的预测文件，无本地模型时返回 404。

## 维护者会话

在项目根目录执行以下例子。会话 cookie 临时保存到当前用户的文件中。用户名、密码取自 `.env`。

```bash
set -a
source .env
set +a
base=http://127.0.0.1:8080/api/v1
cookie="$(mktemp)"
python3 -c 'import json,os; print(json.dumps({
  "username": os.environ["MAINTAINER_USER"],
  "password": os.environ["MAINTAINER_PASSWORD"]
}))' | curl -fsS -c "$cookie" -H 'Content-Type: application/json' \
  -H 'X-Requested-With: KinaseAtlas' --data-binary @- "$base/auth/session"

curl -fsS -b "$cookie" -H 'Content-Type: application/json' \
  -H 'X-Requested-With: KinaseAtlas' --data '{"name":"候选 A","description":"演示"}' "$base/gene-sets"
curl -fsS -b "$cookie" "$base/gene-sets"

curl -fsS -b "$cookie" -X DELETE -H 'X-Requested-With: KinaseAtlas' "$base/auth/session"
rm -f "$cookie"
```

加入成员的 JSON 为 `{"gene_ids":[332,31]}`，端点为 `POST /gene-sets/{set_id}/members`。响应示例为 `{"added":2,"already_present":0,"unique_requested":2}`。比较两个已存在的集合时，请求 `GET /gene-sets/{set_id}/comparison?other=2&op=intersection`，CSV 使用 `&format=csv` 并返回完整筛选结果。示例中的 ID 随实际数据库分配。

## 错误语义

| 状态 | 典型用途 |
|---|---|
| 400 | 字段、编号或分页无效 |
| 401 | 匿名访问需要登录的接口，或账号密码错误 |
| 403 | 拒绝访问别人的集合，或写请求缺少同源标记 |
| 404 | 目标对象或 API 路径不存在 |
| 409 | 当前所有者下已有同名集合 |
| 413 | 请求体大于 32 KiB |
| 415 | 写接口的请求体要求 JSON |
| 422 | 集合成员不在当前基因映射范围内，或超过导出上限 |

失败响应使用 `{"error":{"code":"invalid_parameter","message":"page_size 必须是 1–100 的整数。"}}` 形式。脚本和前端可使用 code 处理具体错误，并向用户展示 message。
