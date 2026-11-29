"""Import and query visual annotations aligned to a frozen protein catalogue."""
import gzip
import hashlib
import json
import re

from psycopg.types.json import Jsonb


def verify_payload(directory):
    manifest = json.loads((directory / "manifest.json").read_bytes())
    data = (directory / "atlas.json.gz").read_bytes()
    if manifest["format"] != 1 or hashlib.sha256(data).hexdigest() != manifest["sha256"]:
        raise ValueError("visualization snapshot format or SHA-256 mismatch")
    payload = json.loads(gzip.decompress(data))
    for model in payload["structures"]:
        key = model["file_name"]
        if not re.fullmatch(r"AF-[A-Z0-9]+-F1-model_v[0-9]+\.pdb\.gz", key):
            raise ValueError("unexpected AlphaFold model filename")
        if hashlib.sha256((directory / "structures" / key).read_bytes()).hexdigest() != model["sha256"]:
            raise ValueError(f"model SHA-256 mismatch for {key}")
    return manifest, payload


def import_atlas(conn, directory, batch_id):
    manifest, payload = verify_payload(directory)
    conn.execute("SELECT pg_advisory_xact_lock(3514, 2)")
    base = conn.execute("SELECT fingerprint FROM import_batch WHERE id = %s", (batch_id,)).fetchone()
    if base is None or base[0] != manifest["base_fingerprint"]:
        raise ValueError("visualization snapshot does not match this protein catalogue")
    existing = conn.execute("SELECT fingerprint FROM atlas_snapshot WHERE batch_id = %s", (batch_id,)).fetchone()
    if existing and existing[0] == manifest["sha256"]:
        return {"visualization": "unchanged_snapshot", "batch_id": batch_id}

    with conn.transaction(), conn.cursor() as cur:
        cur.execute("DELETE FROM atlas_snapshot WHERE batch_id = %s", (batch_id,))
        cur.execute("INSERT INTO atlas_snapshot VALUES (%s, %s, %s, %s)",
                    (batch_id, manifest["sha256"], manifest["retrieved_at"], Jsonb(manifest["sources"])))
        import_proteins(cur, batch_id, payload["proteins"], payload["structures"])
        import_loci(cur, batch_id, payload["loci"], payload["chromosomes"])
    return {"visualization": "imported", "batch_id": batch_id, **manifest["counts"]}


def import_proteins(cur, batch, profiles, models):
    catalogue = {row[0] for row in cur.execute("SELECT accession FROM protein WHERE batch_id = %s", (batch,))}
    if catalogue != {profile["accession"] for profile in profiles}:
        raise ValueError("visualization accession coverage differs from this batch")
    cur.executemany("INSERT INTO protein_profile VALUES (%s, %s, %s, %s)",
                    [(batch, row["accession"], row["length"], row["sequence_sha256"]) for row in profiles])
    with cur.copy("""COPY protein_feature(batch_id, accession, ordinal, kind, start_aa, end_aa,
                                        description, ligand, evidences) FROM STDIN""") as copy:
        for row in profiles:
            for ordinal, feature in enumerate(row["features"], 1):
                if not 1 <= feature["start"] <= feature["end"] <= row["length"]:
                    raise ValueError(f"feature out of bounds for {row['accession']}")
                copy.write_row((batch, row["accession"], ordinal, feature["kind"], feature["start"], feature["end"],
                                feature["description"], feature["ligand"], Jsonb(feature["evidences"])))
    cur.executemany("INSERT INTO protein_model VALUES (%s, %s, %s, %s, %s, %s, %s, %s)", [
        (batch, row["accession"], row["model_id"], row["version"], row["mean_plddt"],
         row["file_name"], row["url"], row["sha256"]) for row in models
    ])


def import_loci(cur, batch, loci, chromosomes):
    gene_ids = dict(cur.execute("""SELECT DISTINCT g.source_id, g.id FROM gene g
        JOIN gene_protein m ON g.id = m.gene_id WHERE g.namespace = 'HGNC' AND m.batch_id = %s""", (batch,)))
    cur.executemany("INSERT INTO atlas_chromosome VALUES (%s, %s, %s)",
                    [(batch, name, length) for name, length in chromosomes.items()])
    for row in loci:
        gene = gene_ids[row["hgnc_id"]]
        if not 1 <= row["start"] <= row["end"] <= chromosomes[row["chromosome"]]:
            raise ValueError(f"locus out of bounds for {row['hgnc_id']}")
        cur.execute("INSERT INTO gene_locus VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (batch, gene, row["ensembl_id"], row["chromosome"], row["start"], row["end"],
                     row["strand"], row["cytoband"], row["transcript"]))
        exons = row["exons"]
        if any(not row["start"] <= start <= end <= row["end"] for start, end in exons):
            raise ValueError(f"exon out of bounds for {row['hgnc_id']}")
        cur.executemany("INSERT INTO gene_exon VALUES (%s, %s, %s, %s, %s)",
                        [(batch, gene, ordinal, start, end) for ordinal, (start, end) in enumerate(exons, 1)])


def protein_model(conn, accession):
    return conn.execute("""SELECT m.model_id, m.version, m.mean_plddt, m.file_name, m.source_url, m.sha256
        FROM current_protein p JOIN protein_model m USING (accession, batch_id)
        WHERE p.accession = %s""", (accession,)).fetchone()


def visualization(conn, accession):
    profile = conn.execute("""SELECT v.length_aa, v.sequence_sha256, a.sources, a.retrieved_at
        FROM current_protein p JOIN protein_profile v USING (accession, batch_id)
        JOIN atlas_snapshot a USING (batch_id) WHERE p.accession = %s""", (accession,)).fetchone()
    features = conn.execute("""SELECT f.ordinal, f.kind, f.start_aa, f.end_aa, f.description, f.ligand, f.evidences
        FROM current_protein p JOIN protein_feature f USING (accession, batch_id)
        WHERE p.accession = %s ORDER BY f.start_aa, f.end_aa, f.ordinal""", (accession,)).fetchall()
    loci = conn.execute("""SELECT l.gene_id, g.symbol, g.source_id, l.ensembl_id, l.chromosome, l.start_bp,
        l.end_bp, c.length_bp AS chromosome_length, l.strand, l.cytoband, l.transcript,
        coalesce((SELECT jsonb_agg(jsonb_build_object('start_bp', e.start_bp, 'end_bp', e.end_bp)
                  ORDER BY e.ordinal) FROM gene_exon e
                  WHERE (e.batch_id, e.gene_id) = (l.batch_id, l.gene_id)), '[]'::jsonb) AS exons
        FROM current_gene_protein m JOIN gene_locus l USING (gene_id, batch_id)
        JOIN gene g ON g.id = l.gene_id
        JOIN atlas_chromosome c USING (batch_id, chromosome)
        WHERE m.accession = %s ORDER BY l.gene_id""", (accession,)).fetchall()
    locations = conn.execute("""SELECT g.go_id, g.label, count(*) AS evidence_count, count(*) OVER () AS terms
        FROM current_annotation a JOIN go_term g USING (go_id)
        WHERE a.accession = %s AND g.aspect = 'CC' AND NOT a.is_negative
        GROUP BY g.go_id, g.label ORDER BY count(*) DESC, g.label, g.go_id LIMIT 50""", (accession,)).fetchall()
    terms = locations[0]["terms"] if locations else 0
    for location in locations:
        location.pop("terms")
    return {"accession": accession, "profile": profile, "model": protein_model(conn, accession),
            "features": features, "loci": loci, "locations": locations, "location_terms": terms}
