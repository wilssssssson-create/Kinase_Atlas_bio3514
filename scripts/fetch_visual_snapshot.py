"""Freeze display metadata for the existing BIO3514 protein catalogue."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests

from fetch_snapshot import UNI, get, groups, json_bytes

HGNC = "https://storage.googleapis.com/public-download-files/hgnc/tsv/tsv/hgnc_complete_set.txt"
ENSEMBL = "https://rest.ensembl.org"
ALPHA = "https://alphafold.ebi.ac.uk"
FIELDS = "accession,length,sequence,ft_domain,ft_act_site,ft_binding,ft_site,ft_mod_res,ft_region,ft_transmem"
MODEL_URL = re.compile(r"https://alphafold\.ebi\.ac\.uk/files/(AF-[A-Z0-9]+-F1-model_v[0-9]+\.pdb)")
TYPES = {
    "Domain": "domain",
    "Region": "region",
    "Transmembrane": "transmembrane",
    "Active site": "active",
    "Binding site": "binding",
    "Site": "site",
    "Modified residue": "modified",
}
DEMO = "P28482 P27361 O15530 Q15118 Q9Y6S9 P15056 P00533 P31749 P00519 P06493 Q06187 P04626 P45983 P42345 P06213 P11309 P08581 P07949".split()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def catalogue(directory):
    with (directory / "uniprot.tsv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    genes = set()
    for row in rows:
        values = set(row["HGNC"].strip(";").split(";")) - {""}
        if len(values) == 1 and len(row["Gene Names (primary)"].split()) == 1:
            genes.update(values)
    return {row["Entry"] for row in rows}, genes


def protein_profile(row):
    sequence = row["sequence"]
    length = sequence["length"]
    if len(sequence["value"]) != length:
        raise ValueError(f"Invalid sequence length for {row['primaryAccession']}")
    features = []
    for item in row.get("features", []):
        if item["type"] not in TYPES:
            continue
        location = item["location"]
        start, end = location.get("start", {}), location.get("end", {})
        if (location.get("sequence") or start.get("modifier") != "EXACT" or end.get("modifier") != "EXACT"
                or not isinstance(start.get("value"), int) or not isinstance(end.get("value"), int)
                or not 1 <= start["value"] <= end["value"] <= length):
            continue
        features.append({
            "kind": TYPES[item["type"]], "start": start["value"], "end": end["value"],
            "description": item.get("description") or None, "ligand": item.get("ligand", {}).get("name"),
            "evidences": item.get("evidences", []),
        })
    return {"accession": row["primaryAccession"], "length": length,
            "sequence_sha256": sha(sequence["value"].encode()), "features": features}


def proteins(base, accessions):
    response = get(UNI, query=base["sources"]["uniprot"]["query"], fields=FIELDS, size=250, format="json")
    profiles = {}
    url = response.url
    while True:
        if response.headers["x-uniprot-release"] != base["sources"]["uniprot"]["release"]:
            raise ValueError("UniProt feature release differs from the base snapshot")
        for row in response.json()["results"]:
            profile = protein_profile(row)
            profiles[profile["accession"]] = profile
        if "next" not in response.links:
            break
        response = get(response.links["next"]["url"])
    if set(profiles) != accessions:
        raise ValueError("UniProt feature catalogue differs from the base snapshot")
    print(f"{len(profiles)} UniProt profiles", flush=True)
    return profiles, url


def describe_genes(ids, use_post):
    if use_post:
        response = requests.post(
            ENSEMBL + "/lookup/id", params={"expand": 1, "species": "homo_sapiens"},
            json={"ids": ids}, timeout=(15, 100),
        )
        response.raise_for_status()
        return response.json()
    result = {}
    for gene_id in ids:
        try:
            result[gene_id] = get(ENSEMBL + "/lookup/id/" + gene_id, expand=1).json()
        except requests.HTTPError as error:
            if error.response.status_code not in (400, 404):
                raise
    return result


def gene_locus(hgnc, row, lengths):
    if (not row or row.get("assembly_name") != "GRCh38" or row.get("species") != "homo_sapiens"
            or row.get("seq_region_name") not in lengths or row.get("object_type") != "Gene"):
        return None
    canonical = (row.get("canonical_transcript") or "").split(".")[0]
    transcript = next((t for t in row.get("Transcript", []) if t["id"] == canonical), None)
    exons = sorted(
        ((e["start"], e["end"]) for e in transcript.get("Exon", []) if
         e.get("seq_region_name") == row["seq_region_name"] and row["start"] <= e["start"] <= e["end"] <= row["end"]),
        key=lambda interval: interval[0],
    ) if transcript else []
    return {
        "hgnc_id": hgnc["hgnc_id"], "ensembl_id": row["id"], "chromosome": row["seq_region_name"],
        "start": row["start"], "end": row["end"], "strand": row["strand"],
        "cytoband": hgnc["location"] or None, "transcript": row.get("canonical_transcript"), "exons": exons,
    }


def loci(genes):
    hgnc = get(HGNC)
    hgnc_rows = [
        row for row in csv.DictReader(io.StringIO(hgnc.content.decode()), delimiter="\t")
        if row["hgnc_id"] in genes and row["status"] == "Approved"
        and re.fullmatch(r"ENSG[0-9]+", row["ensembl_gene_id"])
    ]
    wanted = {row["ensembl_gene_id"]: row for row in hgnc_rows}
    if len(wanted) != len(hgnc_rows) or len({row["hgnc_id"] for row in hgnc_rows}) != len(hgnc_rows):
        raise ValueError("HGNC and Ensembl mapping is not one to one within this snapshot")
    info = get(ENSEMBL + "/info/data").json()
    assembly = get(ENSEMBL + "/info/assembly/homo_sapiens").json()
    lengths = {item["name"]: item["length"] for item in assembly["top_level_region"] if item["coord_system"] == "chromosome"}
    ids = sorted(wanted)
    try:
        first = describe_genes(ids[:2], True)
        use_post = any(row and "Transcript" in row for row in first.values())
    except requests.RequestException:
        use_post = False
    result = []
    with ThreadPoolExecutor(max_workers=8 if not use_post else 4) as pool:
        for position, rows in enumerate(pool.map(
            lambda batch: describe_genes(batch, use_post), groups(ids, 22 if use_post else 8)
        ), 1):
            for gene_id, row in rows.items():
                if gene_id not in wanted:
                    continue
                locus = gene_locus(wanted[gene_id], row, lengths)
                if locus:
                    result.append(locus)
            if position % 5 == 0:
                print(f"{len(result)} Ensembl loci so far", flush=True)
    if info != get(ENSEMBL + "/info/data").json():
        raise ValueError("Ensembl release changed during collection")
    if len(result) < len(genes) * 0.95:
        raise ValueError("Fewer than 95% of HGNC IDs have a verified locus")
    return sorted(result, key=lambda row: row["hgnc_id"]), lengths, {
        "hgnc": {"url": HGNC, "last_modified": hgnc.headers.get("Last-Modified"), "sha256": sha(hgnc.content)},
        "ensembl": {"url": ENSEMBL, "release": info["releases"][0], "assembly": assembly["assembly_name"],
                    "accession": assembly["assembly_accession"], "lookup": "POST" if use_post else "GET"},
    }


def model(profile):
    accession = profile["accession"]
    try:
        response = get(f"{ALPHA}/api/prediction/{accession}")
    except requests.HTTPError as error:
        if error.response.status_code == 404:
            return None
        raise
    for row in response.json():
        source = row.get("pdbUrl") or ""
        match = MODEL_URL.fullmatch(source)
        if (not match or row.get("entryId") != f"AF-{accession}-F1"
                or row.get("uniprotAccession") != accession or row.get("uniprotStart") != 1
                or row.get("uniprotEnd") != profile["length"]
                or sha((row.get("sequence") or "").encode()) != profile["sequence_sha256"]):
            continue
        pdb = get(source).content
        trace = [line for line in pdb.splitlines() if line.startswith(b"ATOM  ") and line[12:16].strip() == b"CA"]
        if len(trace) != profile["length"]:
            raise ValueError(f"Unexpected C-alpha count for {accession}")
        zipped = gzip.compress(pdb, mtime=0)
        file_name = match[1] + ".gz"
        print(f"Verified {row['entryId']} v{row['latestVersion']}", flush=True)
        return {"accession": accession, "model_id": row["entryId"], "version": row["latestVersion"],
                "mean_plddt": row.get("globalMetricValue"), "file_name": file_name, "url": source,
                "sha256": sha(zipped)}, zipped
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path, help="Directory containing the checked-in base snapshot")
    parser.add_argument("output", type=Path, help="Directory for the visualization snapshot")
    args = parser.parse_args()
    base = json.loads((args.base / "manifest.json").read_bytes())
    accessions, genes = catalogue(args.base)
    with ThreadPoolExecutor(max_workers=2) as pool:
        task = pool.submit(loci, genes)
        profiles, url = proteins(base, accessions)
        with ThreadPoolExecutor(max_workers=5) as model_pool:
            models = [value for value in model_pool.map(model, (profiles[a] for a in DEMO if a in profiles)) if value]
        positions, lengths, sources = task.result()
    data = {"proteins": sorted(profiles.values(), key=lambda row: row["accession"]),
            "loci": positions, "chromosomes": lengths, "structures": [row for row, _ in models]}
    payload = gzip.compress(json_bytes(data), mtime=0)
    manifest = {
        "format": 1, "base_fingerprint": sha(json_bytes(base["sha256"])),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "sha256": sha(payload), "sources": {**sources,
            "uniprot": {"url": url, "release": base["sources"]["uniprot"]["release"]},
            "alphafold": {"url": ALPHA, "license": "CC BY 4.0"}},
        "counts": {"proteins": len(profiles), "loci": len(positions), "models": len(models),
                   "features": sum(len(row["features"]) for row in profiles.values()),
                   "exons": sum(len(row["exons"]) for row in positions)},
    }
    target = args.output
    (target / "structures").mkdir(parents=True, exist_ok=True)
    for row, value in models:
        (target / "structures" / row["file_name"]).write_bytes(value)
    (target / "atlas.json.gz").write_bytes(payload)
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest["counts"]))


if __name__ == "__main__":
    main()
