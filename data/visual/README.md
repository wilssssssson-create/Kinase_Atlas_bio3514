# 可视化补充快照

该快照与 `../manifest.json` 的目录指纹绑定。重建时自动验证 `atlas.json.gz` 和每份模型的 SHA-256。625 个目录蛋白质具有 UniProt 序列长度和摘要，624 个 HGNC 基因具有 GRCh38 位置，共收录 10,201 条精确残基特征、10,324 段 canonical transcript 外显子和 18 份 AlphaFold DB 模型。采集工具时钟为 2026-11-29 UTC，时间和数据版本以 [manifest.json](manifest.json) 为准。

| 数据 | 来源和口径 |
|---|---|
| 蛋白质长度、残基特征及证据 | UniProtKB 2026_04，保留 7 类特征，导入范围限标准条目、精确开始/结束坐标、且整个区间在序列范围内。表只保存长度与 SHA-256，坐标为 1 起始闭区间。[UniProt REST 字段](https://www.uniprot.org/help/return_fields) · [UniProt 许可](https://www.uniprot.org/help/license) |
| HGNC ↔ Ensembl | HGNC 完整表按底库 HGNC ID 取获批映射及 cytoband。只保存与课程子集有关的数据。[HGNC 下载说明](https://www.genenames.org/download/archive/) |
| 基因组与外显子位置 | Ensembl 116，GRCh38.p14（GCA_000001405.29）。基因范围和 strand 从 gene lookup 读取，外显子属于 Ensembl canonical transcript。位置均为 1 起始闭区间。[Ensembl lookup](https://rest.ensembl.org/documentation/info/lookup_post) · [数据使用条款](https://www.ensembl.org/info/about/legal/disclaimer.html) |
| 三维结构与可信度 | AlphaFold DB v6 模型文件。使用相同主 accession、完整模型范围及一致的序列 SHA-256；文件以 gzip 原样保存。PDB B-factor 列用作局部 pLDDT 着色，均值引自 AlphaFold DB。AlphaFold Data © DeepMind Technologies Limited，CC BY 4.0。[AlphaFold API](https://alphafold.ebi.ac.uk/api-docs) · [许可证](https://alphafold.ebi.ac.uk/assets/License-Disclaimer.pdf) · [方法论文](https://doi.org/10.1038/s41586-021-03819-2) |

细胞定位直接计算自底库的正向 GO Cellular Component 注释，每个术语的大小表示证据行数。GO 组分是蛋白质层面的注释，残基高亮来自 UniProt 的精确特征位置。

```bash
python3 -m pip install -r scripts/requirements.txt
python3 scripts/fetch_visual_snapshot.py data /tmp/kinase-visual-snapshot
```

在线端点更新到新发布版时，采集工具会检查与底库的版本和 accession 范围。验收可直接使用已交付快照。
