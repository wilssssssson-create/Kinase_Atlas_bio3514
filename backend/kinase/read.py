from psycopg import sql

GENE_COLUMNS = '''
    g.id, g.namespace, g.source_id, g.symbol, g.taxon_id,
    COALESCE((SELECT array_agg(a.alias ORDER BY a.alias) FROM current_gene_alias a
              WHERE a.gene_id = g.id), ARRAY[]::text[]) AS aliases,
    COALESCE((SELECT array_agg(m.accession ORDER BY m.accession) FROM current_gene_protein m
              WHERE m.gene_id = g.id), ARRAY[]::text[]) AS accessions
'''

GENE_MATCH = '''
    SELECT id AS gene_id FROM gene WHERE lower(symbol) = %(q)s OR lower(source_id) = %(q)s
    UNION
    SELECT gene_id FROM current_gene_alias WHERE lower(alias) = %(q)s
    UNION
    SELECT m.gene_id FROM current_gene_protein m JOIN current_protein p USING (accession)
    WHERE m.accession = upper(%(q)s) OR lower(p.entry_name) = %(q)s
'''


def page(conn, query, params, order, number, size):
    base = sql.SQL("WITH result AS ({}) SELECT ").format(sql.SQL(query))
    total = conn.execute(base + sql.SQL("count(*) AS total FROM result"), params).fetchone()["total"]
    statement = base + sql.SQL("* FROM result ORDER BY {} LIMIT %(limit)s OFFSET %(offset)s").format(sql.SQL(order))
    rows = conn.execute(statement, {**params, "limit": size, "offset": (number - 1) * size}).fetchall()
    return {"items": rows, "total": total, "page": number, "page_size": size}


def genes(conn, filters, number, size):
    clauses = ["EXISTS (SELECT FROM current_gene_protein m WHERE m.gene_id = g.id)"]
    if "q" in filters:
        clauses.append(f"g.id IN ({GENE_MATCH})")
    if "species" in filters:
        clauses.append("g.taxon_id = %(species)s")
    if "go" in filters:
        clauses.append("""EXISTS (SELECT FROM current_gene_protein m JOIN current_annotation a USING (accession)
                           WHERE m.gene_id = g.id AND a.go_id = %(go)s AND NOT a.is_negative)""")
    return page(conn, f"SELECT {GENE_COLUMNS} FROM gene g WHERE {' AND '.join(clauses)}",
                filters, "symbol, id", number, size)


def proteins(conn, go_ids, number, size):
    return page(conn, """WITH matches AS (
        SELECT accession FROM current_annotation WHERE go_id = %(first)s AND NOT is_negative
        INTERSECT
        SELECT accession FROM current_annotation WHERE go_id = %(second)s AND NOT is_negative
    )
    SELECT p.accession, p.protein_name, p.entry_name, p.taxon_id
    FROM matches JOIN current_protein p USING (accession)""",
                {"first": go_ids[0], "second": go_ids[-1]}, "accession", number, size)


def detail(conn, accession):
    protein = conn.execute("""SELECT p.*, s.scientific_name, i.version AS uniprot_version
        FROM current_protein p JOIN species s USING (taxon_id)
        JOIN import_source i ON i.batch_id = p.batch_id AND i.name = 'uniprot'
        WHERE p.accession = %s""", (accession,)).fetchone()
    if protein is None:
        return None
    protein["genes"] = conn.execute(f"""SELECT {GENE_COLUMNS}, m.mapping_rule
        FROM current_gene_protein m JOIN gene g ON m.gene_id = g.id
        WHERE m.accession = %s ORDER BY g.id""", (accession,)).fetchall()
    return protein


def annotations(conn, accession, filters, number, size):
    clauses = ["a.accession = %(accession)s"]
    for parameter, field in [("aspect", "g.aspect"), ("evidence", "a.evidence_code"),
                             ("go", "a.go_id"), ("reference", "a.reference_id")]:
        if parameter in filters:
            clauses.append(f"{field} = %({parameter})s")
    if filters["polarity"] != "all":
        clauses.append("a.is_negative = %(is_negative)s")
    params = {**filters, "accession": accession, "is_negative": filters["polarity"] == "negative"}
    return page(conn, f"""SELECT a.id, a.source_key, a.accession, a.go_id, g.label, g.aspect,
        a.relation, a.is_negative, a.evidence_code, a.eco_id, a.reference_id,
        a.assigned_by, a.evidence_date, a.batch_id, s.version AS quickgo_version,
        t.version AS ontology_version, a.with_from, a.extensions
        FROM current_annotation a JOIN go_term g USING (go_id)
        JOIN import_source s ON s.batch_id = a.batch_id AND s.name = 'quickgo'
        JOIN import_source t ON t.batch_id = g.batch_id AND t.name = 'ontology'
        WHERE {' AND '.join(clauses)}""", params, "aspect, evidence_code NULLS LAST, reference_id NULLS LAST, id", number, size)


def statistics(conn, group, filters):
    field = {"aspect": "g.aspect", "evidence": "a.evidence_code"}[group]
    return conn.execute(f"""SELECT {field} AS category, count(*) AS annotation_count,
        count(DISTINCT a.accession) AS protein_count
        FROM current_annotation a JOIN go_term g USING (go_id)
        WHERE (%(include_negative)s OR NOT a.is_negative)
          AND (%(accession)s::text IS NULL OR a.accession = %(accession)s)
          AND (%(aspect)s::text IS NULL OR g.aspect = %(aspect)s)
        GROUP BY {field} ORDER BY {field} NULLS LAST""", filters).fetchall()


def batch_summary(conn):
    return conn.execute("""SELECT
        (SELECT count(*) FROM current_protein) AS proteins,
        (SELECT count(DISTINCT gene_id) FROM current_gene_protein) AS genes,
        (SELECT count(*) FROM current_annotation) AS annotations,
        (SELECT count(DISTINCT go_id) FROM current_annotation) AS terms,
        (SELECT count(*) FROM current_annotation WHERE is_negative) AS negative_annotations,
        (SELECT max(id) FROM import_batch) AS batch_id,
        (SELECT version FROM import_source WHERE name='uniprot' ORDER BY batch_id DESC LIMIT 1) AS uniprot_version
    """).fetchone()
