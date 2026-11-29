# 冻结快照

2026-11-29 06:41:52–06:44:27 UTC。时间、版本、检索参数、原始行数和校验和以 [manifest.json](manifest.json) 为准。导入器验证全部输入文件的 SHA-256 后才改表。

| 文件 | 来源与范围 | 许可及引用 |
|---|---|---|
| `uniprot.tsv` | UniProtKB Swiss-Prot 2026_04，检索式 `reviewed:true AND organism_id:9606 AND keyword:KW-0418`，625 行。保留 accession、名称、基因、物种及 HGNC 交叉引用。 | UniProt Consortium，CC BY 4.0。[API 文档](https://www.uniprot.org/help/api) · [许可](https://www.uniprot.org/help/license) · [版本目录](https://sparql.uniprot.org/.well-known/void) |
| `quickgo.jsonl.gz` | QuickGO / UniProt-GOA。按 32 个 accession 分组，以 200 条一页请求并检查分页行数及来源 ID。每行一个返回的 JSON 对象，按来源 ID 整理。共 49,670 行。`annotation/about` 报告时间为 2026-07-28 10:08。 | EMBL-EBI QuickGO、UniProt-GOA 和各注释提供者。沿用开放来源数据许可，保留 `assignedBy` 和参考 ID。[QuickGO API](https://www.ebi.ac.uk/QuickGO/api/index.html) · [UniProt-GOA](https://www.ebi.ac.uk/GOA/) · [GO 许可和引用](https://geneontology.org/docs/go-citation-policy/) |
| `go-terms.json.gz` | QuickGO 本体端点。所用术语 3,961 条，版本为 2026-11-21 的 GO-plus。本地关系库存储实际术语与元信息。 | Gene Ontology Consortium，CC BY 4.0。[版本文件](https://purl.obolibrary.org/obo/go/releases/2026-11-21/extensions/go-plus.owl) · [许可及引文](https://geneontology.org/docs/go-citation-policy/) |

最初的开题报告记录了 UniProt 2026_03。实验最终冻结 2026_04，沿用检索式，两个版本的命中总数均为 625。相同总数无法证明集合成员在两个版本间完全相同。注释索引时间、本体版本和本地采集时间分别记录。

45 条原始注释通过 accession 查询命中，但返回的 gene-product 标识含 isoform 或加工产物后缀。项目保留原始行与拒绝理由，当前范围仅接受完整匹配的主 accession。P12532 的蛋白质记录可以查阅，其基因主名或交叉引用无法按本项目的规则唯一对应。快照仅包含公开元信息和功能证据。

执行 `python scripts/fetch_snapshot.py <新的快照目录>` 可按同一口径重新采集。在线更新会改变内容。原始发布状态以随项目提交的文件为准。
