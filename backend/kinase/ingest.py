"""Validate and merge one complete snapshot in the caller's transaction."""
import csv
import gzip
import hashlib
import json
import re
from datetime import datetime

from psycopg.types.json import Jsonb

ASPECT = {"molecular_function": "MF", "biological_process": "BP", "cellular_component": "CC"}
FILES = {"uniprot": "uniprot.tsv", "quickgo": "quickgo.jsonl.gz", "ontology": "go-terms.json.gz"}
FIELDS = (
    "accession", "go_id", "relation", "is_negative", "evidence_code", "eco_id",
    "reference_id", "assigned_by", "evidence_date", "with_from", "extensions",
)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def check(value, pattern, label):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError(f"invalid_{label}")
    return value


def optional(value):
    return value.strip() or None if isinstance(value, str) else None


def import_catalogue(conn, directory, batch, expected):
    with (directory / FILES["uniprot"]).open(newline="", encoding="utf-8") as handle:
        proteins = list(csv.DictReader(handle, delimiter="\t"))
    if len(proteins) != expected or len({row["Entry"] for row in proteins}) != expected or not proteins:
        raise ValueError("manifest protein count/identity mismatch")
    with gzip.open(directory / FILES["ontology"], "rt", encoding="utf-8") as handle:
        terms = json.load(handle)
    accepted_terms = set()
    with conn.cursor() as cur:
        cur.execute("INSERT INTO species VALUES (9606, 'Homo sapiens', '人类') ON CONFLICT DO NOTHING")
        for row in sorted(proteins, key=lambda item: item["Entry"]):
            accession = check(row["Entry"], r"[A-Z0-9]{6}(?:[A-Z0-9]{4})?", "accession")
            if row["Organism (ID)"] != "9606":
                raise ValueError(f"non-human catalogue record: {accession}")
            cur.execute("""INSERT INTO protein VALUES (%s, %s, %s, 9606, %s)
                ON CONFLICT (accession) DO UPDATE SET entry_name = excluded.entry_name,
                    protein_name = excluded.protein_name, batch_id = excluded.batch_id""",
                (accession, row["Entry Name"], row["Protein names"], batch))
            symbols = row["Gene Names (primary)"].split()
            hgnc = sorted(set(row["HGNC"].strip(";").split(";")) - {""})
            if len(symbols) != 1 or len(hgnc) > 1 or (hgnc and not re.fullmatch(r"HGNC:[0-9]+", hgnc[0])):
                reject(cur, batch, "mapping", accession, "missing_or_ambiguous_gene_mapping", row)
                continue
            namespace, source_id, rule = (
                ("HGNC", hgnc[0], "UniProtKB HGNC xref") if hgnc
                else ("UniProtKB-gene", f"UniProtKB:{accession}", "UniProtKB named gene")
            )
            cur.execute("""INSERT INTO gene(namespace, source_id, taxon_id, symbol)
                VALUES (%s, %s, 9606, %s) ON CONFLICT (namespace, source_id)
                DO UPDATE SET symbol = excluded.symbol RETURNING id""", (namespace, source_id, symbols[0]))
            gene_id = cur.fetchone()[0]
            cur.execute("""INSERT INTO gene_protein VALUES (%s, %s, %s, %s)
                ON CONFLICT (gene_id, accession) DO UPDATE SET
                    batch_id = excluded.batch_id, mapping_rule = excluded.mapping_rule""",
                (gene_id, accession, rule, batch))
            cur.executemany("""INSERT INTO gene_alias VALUES (%s, %s, %s)
                ON CONFLICT (gene_id, alias) DO UPDATE SET batch_id = excluded.batch_id""",
                [(gene_id, alias, batch) for alias in sorted(set(row["Gene Names (synonym)"].split()) - set(symbols))])
        for row in terms:
            go_id = check(row["id"], r"GO:[0-9]{7}", "go_term")
            if go_id in accepted_terms:
                raise ValueError(f"duplicate term: {go_id}")
            accepted_terms.add(go_id)
            cur.execute("""INSERT INTO go_term(go_id, label, aspect, batch_id, is_obsolete)
                VALUES (%s,%s,%s,%s,%s) ON CONFLICT (go_id) DO UPDATE SET
                    label = excluded.label, aspect = excluded.aspect, batch_id = excluded.batch_id,
                    is_obsolete = excluded.is_obsolete""",
                (go_id, row["name"], ASPECT[row["aspect"]], batch, row["isObsolete"]))
    return {row["Entry"] for row in proteins}, accepted_terms


def reject(cur, batch, entity, source_id, reason, row):
    cur.execute("""INSERT INTO import_rejection(batch_id, entity_type, source_id, reason, source_row)
        VALUES (%s,%s,%s,%s,%s)""", (batch, entity, source_id, reason, Jsonb(row)))


def read_annotation(row, accessions, terms):
    identifier = optional(row.get("geneProductId"))
    if row.get("taxonId") != 9606:
        raise ValueError("out_of_scope_taxon")
    namespace, _, accession = (identifier or "").partition(":")
    if namespace != "UniProtKB" or accession not in accessions:
        raise ValueError("unmapped_protein")
    if row.get("goId") not in terms:
        raise ValueError("unmapped_go_term")
    qualifier = [part.strip() for part in (optional(row.get("qualifier")) or "").split("|") if part.strip()]
    relation = "|".join(sorted(set(qualifier) - {"NOT"})) or None
    evidence = optional(row.get("goEvidence"))
    eco = optional(row.get("evidenceCode"))
    if evidence:
        check(evidence, "[A-Z]{2,4}", "evidence_code")
    if eco:
        check(eco, "ECO:[0-9]{7}", "eco_id")
    evidence_date = optional(row.get("date"))
    if evidence_date:
        check(evidence_date, "[0-9]{8}", "evidence_date")
        try:
            evidence_date = datetime.strptime(evidence_date, "%Y%m%d").date()
        except ValueError as error:
            raise ValueError("invalid_evidence_date") from error
    values = (
        accession, row["goId"], relation, "NOT" in qualifier, evidence, eco,
        optional(row.get("reference")), optional(row.get("assignedBy")), evidence_date,
        row.get("withFrom"), row.get("extensions"),
    )
    key = optional(row.get("id"))
    if key is None:
        identity = (*values[:8], evidence_date.isoformat() if evidence_date else None, *values[9:])
        key = "sha256:" + digest(identity)
    return key, values


def stage_annotations(conn, directory, batch, accessions, terms, expected):
    rows = {}
    rejections = []
    input_count = duplicates = 0
    with gzip.open(directory / FILES["quickgo"], "rt", encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            input_count += 1
            try:
                key, values = read_annotation(row, accessions, terms)
            except ValueError as error:
                rejections.append((optional(row.get("id")) or optional(row.get("geneProductId")), str(error), row))
                continue
            if key in rows:
                if rows[key] != values:
                    raise ValueError(f"conflicting records for annotation identity {key}")
                duplicates += 1
            rows[key] = values
    if input_count != expected or not rows:
        raise ValueError("manifest annotation count mismatch or empty valid snapshot")
    names = ", ".join(FIELDS)
    conn.execute(f"""CREATE TEMP TABLE stage_annotation ON COMMIT DROP AS
        SELECT source_key, {names} FROM annotation WITH NO DATA""")
    with conn.cursor() as cur:
        for source_id, reason, row in rejections:
            reject(cur, batch, "annotation", source_id, reason, row)
        with cur.copy(f"COPY stage_annotation(source_key, {names}) FROM STDIN") as stream:
            for key, values in rows.items():
                context = tuple(Jsonb(value) if value is not None else None for value in values[-2:])
                stream.write_row((key, *values[:-2], *context))
    conn.execute("ALTER TABLE stage_annotation ADD PRIMARY KEY (source_key)")
    conn.execute("ANALYZE stage_annotation")
    return input_count, duplicates, len(rejections)


def merge_annotations(conn, batch, counts):
    input_count, duplicates, rejected = counts
    previous = ", ".join(f"a.{name}" for name in FIELDS)
    incoming = ", ".join(f"s.{name}" for name in FIELDS)
    assignments = ", ".join(f"{name} = s.{name}" for name in FIELDS)
    changed = f"(a.withdrawn_batch_id IS NOT NULL OR ROW({previous}) IS DISTINCT FROM ROW({incoming}))"
    updated = conn.execute(f"""INSERT INTO annotation_revision
        (annotation_id, changed_in_batch_id, previous_batch_id, change_kind, previous_payload)
        SELECT a.id, %s, a.batch_id,
            CASE WHEN a.withdrawn_batch_id IS NOT NULL THEN 'reactivated' ELSE 'updated' END,
            to_jsonb(a) - 'id' - 'batch_id'
        FROM annotation a JOIN stage_annotation s USING (source_key) WHERE {changed}""", (batch,)).rowcount
    conn.execute(f"""UPDATE annotation a SET {assignments}, batch_id = %s, withdrawn_batch_id = NULL
        FROM stage_annotation s WHERE a.source_key = s.source_key AND {changed}""", (batch,))
    inserted = conn.execute(f"""INSERT INTO annotation(source_key, {', '.join(FIELDS)}, batch_id)
        SELECT s.source_key, {incoming}, %s FROM stage_annotation s
        WHERE NOT EXISTS (SELECT FROM annotation a WHERE a.source_key = s.source_key)
        ORDER BY s.source_key""", (batch,)).rowcount
    withdrawn = conn.execute("""WITH missing AS (
            UPDATE annotation a SET withdrawn_batch_id = %s
            WHERE withdrawn_batch_id IS NULL
                AND NOT EXISTS (SELECT FROM stage_annotation s WHERE s.source_key = a.source_key)
            RETURNING a.*
        )
        INSERT INTO annotation_revision
            (annotation_id, changed_in_batch_id, previous_batch_id, change_kind, previous_payload)
        SELECT id, %s, batch_id, 'withdrawn',
            (to_jsonb(missing) - 'id' - 'batch_id') || '{"withdrawn_batch_id":null}'::jsonb
        FROM missing""", (batch, batch)).rowcount
    unchanged = input_count - duplicates - rejected - updated - inserted
    conn.execute("""UPDATE import_batch SET inserted_annotations=%s, updated_annotations=%s,
        duplicate_annotations=%s, unchanged_annotations=%s, rejected_annotations=%s, withdrawn_annotations=%s
        WHERE id=%s""", (inserted, updated, duplicates, unchanged, rejected, withdrawn, batch))


def import_snapshot(conn, directory):
    manifest = json.loads((directory / "manifest.json").read_bytes())
    if manifest["format"] != 1 or manifest["taxon"] != 9606:
        raise ValueError("unsupported snapshot format or taxon")
    checksums = {name: hashlib.sha256((directory / name).read_bytes()).hexdigest() for name in FILES.values()}
    if checksums != manifest["sha256"]:
        raise ValueError("snapshot SHA-256 verification failed")
    sources = manifest["sources"]
    fingerprint = digest(checksums)
    acquired = datetime.fromisoformat(manifest["finished_at"])
    if acquired.tzinfo is None:
        raise ValueError("snapshot timestamp must include timezone")

    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(3514, 2)")
        existing = conn.execute("SELECT id FROM import_batch WHERE fingerprint = %s", (fingerprint,)).fetchone()
        if existing:
            return {"batch_id": existing[0], "status": "unchanged_snapshot"}
        last = conn.execute("SELECT max(acquired_at) FROM import_batch").fetchone()[0]
        if last is not None and acquired <= last:
            raise ValueError("new snapshot must be newer than the current snapshot")
        counts = manifest["counts"]
        batch = conn.execute("""INSERT INTO import_batch(fingerprint, acquired_at, input_annotations)
            VALUES (%s,%s,%s) RETURNING id""", (fingerprint, acquired, counts["annotations"])).fetchone()[0]
        versions = {
            "uniprot": sources["uniprot"]["release"],
            "quickgo": sources["quickgo"]["about"]["timestamp"],
            "ontology": sources["ontology"]["about"]["version"],
        }
        with conn.cursor() as cur:
            cur.executemany("""INSERT INTO import_source VALUES (%s,%s,%s,%s,%s,%s,%s)""", [
                (batch, name, sources[name]["url"], versions[name], file, checksums[file], Jsonb(sources[name]))
                for name, file in FILES.items()
            ])
        accessions, terms = import_catalogue(conn, directory, batch, counts["proteins"])
        if len(terms) != counts["terms"]:
            raise ValueError("manifest GO term count mismatch")
        staged = stage_annotations(conn, directory, batch, accessions, terms, counts["annotations"])
        merge_annotations(conn, batch, staged)
    return {"batch_id": batch, "status": "imported"}
