\pset pager off
SELECT version();
ANALYZE;

\echo 'PDK1 alias search | lower(alias) = pdk1'
EXPLAIN (ANALYZE, BUFFERS)
SELECT gene_id FROM current_gene_alias WHERE lower(alias) = 'pdk1';

\echo 'Dual GO with partial B-tree | output by accession'
EXPLAIN (ANALYZE, BUFFERS)
SELECT accession FROM current_annotation WHERE go_id = 'GO:0004674' AND NOT is_negative
INTERSECT
SELECT accession FROM current_annotation WHERE go_id = 'GO:0005524' AND NOT is_negative;

BEGIN;
DROP INDEX annotation_go_positive;

\echo 'Dual GO without partial B-tree | full GO FK index available'
EXPLAIN (ANALYZE, BUFFERS)
SELECT accession FROM current_annotation WHERE go_id = 'GO:0004674' AND NOT is_negative
INTERSECT
SELECT accession FROM current_annotation WHERE go_id = 'GO:0005524' AND NOT is_negative;
ROLLBACK;
