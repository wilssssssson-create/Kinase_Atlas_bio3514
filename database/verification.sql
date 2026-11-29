\pset pager off
\echo 'Q1 | 歧义别名：候选基因粒度'
WITH matched AS (
    SELECT id FROM gene WHERE lower(symbol) = 'pdk1'
    UNION
    SELECT gene_id FROM current_gene_alias WHERE lower(alias) = 'pdk1'
)
SELECT g.symbol, g.source_id, m.accession
FROM matched JOIN gene g USING (id) JOIN current_gene_protein m ON m.gene_id = g.id
ORDER BY g.symbol;

\echo 'Q2 | MAPK1 的同一 GO 术语：证据粒度'
SELECT source_key, evidence_code, reference_id, assigned_by, is_negative
FROM current_annotation
WHERE accession = 'P28482' AND go_id = 'GO:0004674' ORDER BY source_key;

\echo 'Q3 | 两个直接正向术语：蛋白质粒度'
WITH matching AS (
    SELECT accession FROM current_annotation WHERE go_id = 'GO:0004674' AND NOT is_negative
    INTERSECT
    SELECT accession FROM current_annotation WHERE go_id = 'GO:0005524' AND NOT is_negative
)
SELECT count(*) AS proteins, bool_or(accession = 'P28482') AS includes_mapk1
FROM matching;

\echo 'Q4 | 比较按行计数与按蛋白质去重'
SELECT g.aspect, count(*) AS evidence_rows, count(DISTINCT a.accession) AS proteins
FROM current_annotation a JOIN go_term g USING (go_id)
WHERE NOT a.is_negative GROUP BY g.aspect ORDER BY g.aspect;

\echo 'Q5 | 手工集合：A 为 MAPK1、PDK1，B 为 PDK1、PDPK1'
WITH a(gene_id) AS (SELECT id FROM gene WHERE source_id IN ('HGNC:6871','HGNC:8809')),
     b(gene_id) AS (SELECT id FROM gene WHERE source_id IN ('HGNC:8809','HGNC:8816')),
     common AS (SELECT gene_id FROM a INTERSECT SELECT gene_id FROM b),
     combined AS (SELECT gene_id FROM a UNION SELECT gene_id FROM b),
     left_only AS (SELECT gene_id FROM a EXCEPT SELECT gene_id FROM b),
     results AS (
         SELECT 'intersection' AS operation, gene_id FROM common
         UNION ALL SELECT 'union', gene_id FROM combined
         UNION ALL SELECT 'a_minus_b', gene_id FROM left_only
     )
SELECT operation, string_agg(symbol, ', ' ORDER BY symbol) AS genes
FROM results JOIN gene ON gene.id = results.gene_id GROUP BY operation ORDER BY operation;

\echo 'Q6 | 导入结果与拒绝分类'
SELECT id, input_annotations, inserted_annotations, rejected_annotations FROM import_batch ORDER BY id;
SELECT batch_id, entity_type, reason, count(*) FROM import_rejection GROUP BY 1,2,3 ORDER BY 1,2,3;
