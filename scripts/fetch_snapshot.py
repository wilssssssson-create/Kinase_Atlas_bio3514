"""Freeze human UniProt metadata and QuickGO annotations for offline import."""
import argparse
import csv
import gzip
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

UNI = "https://rest.uniprot.org/uniprotkb/search"
QUICK = "https://www.ebi.ac.uk/QuickGO/services"
QUERY = "reviewed:true AND organism_id:9606 AND keyword:KW-0418"
FIELDS = "accession,id,protein_name,gene_primary,gene_synonym,organism_id,xref_hgnc"


def get(url, **params):
    with requests.Session() as client:
        client.mount("https://", HTTPAdapter(max_retries=Retry(
            total=4, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504]
        )))
        response = client.get(url, params=params, headers={"Accept": "application/json"}, timeout=(15, 90))
        response.raise_for_status()
        return response


def freeze_annotations(accessions):
    params = {
        "geneProductId": ",".join("UniProtKB:" + item for item in accessions),
        "limit": 200, "includeFields": "goName", "taxonId": 9606,
    }
    first = get(QUICK + "/annotation/search", **params, page=1).json()
    hits = first["numberOfHits"]
    rows = first["results"]
    for page in range(2, first["pageInfo"]["total"] + 1):
        result = get(QUICK + "/annotation/search", **params, page=page).json()
        if result["numberOfHits"] != hits or result["pageInfo"]["current"] != page:
            raise ValueError(f"QuickGO page count changed for {accessions[0]}")
        rows.extend(result["results"])
    if len(rows) != hits or len({row["id"] for row in rows}) != hits:
        raise ValueError(f"QuickGO pages did not contain {hits} distinct rows for {accessions[0]}")
    print(f"{accessions[0]}… {hits} annotations", flush=True)
    return rows


def freeze_terms(ids):
    terms = get(QUICK + "/ontology/go/terms/" + ",".join(ids)).json()["results"]
    if {term["id"] for term in terms} != set(ids):
        raise ValueError(f"Missing GO terms in group beginning {ids[0]}")
    return terms


def groups(items, size):
    return [items[i:i + size] for i in range(0, len(items), size)]


def json_bytes(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    started = datetime.now(timezone.utc)
    annot_before = get(QUICK + "/annotation/about").json()["annotation"]
    go_before = get(QUICK + "/ontology/go/about").json()["go"]

    first = get(UNI, query=QUERY, fields=FIELDS, size=500, format="tsv")
    response = first
    uniprot = first.content
    while "next" in response.links:
        response = get(response.links["next"]["url"])
        if response.headers["x-uniprot-release"] != first.headers["x-uniprot-release"]:
            raise ValueError("UniProt release changed during pagination")
        uniprot += response.content.split(b"\n", 1)[1]
    accessions = sorted(row["Entry"] for row in csv.DictReader(io.StringIO(uniprot.decode()), delimiter="\t"))
    if len(set(accessions)) != len(accessions) or len(accessions) != int(first.headers["x-total-results"]):
        raise ValueError("UniProt pagination mismatch")

    with ThreadPoolExecutor(max_workers=6) as pool:
        annotations = [row for group in pool.map(freeze_annotations, groups(accessions, 32)) for row in group]
        ids = sorted({row["goId"] for row in annotations})
        terms = [row for group in pool.map(freeze_terms, groups(ids, 50)) for row in group]
    if (annot_before != get(QUICK + "/annotation/about").json()["annotation"]
            or go_before != get(QUICK + "/ontology/go/about").json()["go"]):
        raise ValueError("QuickGO metadata changed during collection")

    payload = {
        "uniprot.tsv": uniprot,
        "quickgo.jsonl.gz": gzip.compress(b"".join(
            json_bytes(row) + b"\n" for row in sorted(annotations, key=lambda row: row["id"])
        ), mtime=0),
        "go-terms.json.gz": gzip.compress(json_bytes(sorted(terms, key=lambda row: row["id"])), mtime=0),
    }
    manifest = {
        "format": 1, "started_at": started.isoformat(), "finished_at": datetime.now(timezone.utc).isoformat(),
        "taxon": 9606, "counts": {"proteins": len(accessions), "annotations": len(annotations), "terms": len(terms)},
        "sources": {
            "uniprot": {"url": first.url, "query": QUERY, "release": first.headers["x-uniprot-release"],
                        "release_date": first.headers["x-uniprot-release-date"]},
            "quickgo": {"url": QUICK + "/annotation/search", "about": annot_before,
                        "parameters": {"taxonId": 9606, "limit": 200, "includeFields": "goName", "accessions_per_query": 32}},
            "ontology": {"url": QUICK + "/ontology/go/terms/{ids}", "about": go_before},
        },
        "sha256": {name: hashlib.sha256(content).hexdigest() for name, content in payload.items()},
    }
    args.directory.mkdir(parents=True, exist_ok=True)
    for name, content in payload.items():
        (args.directory / name).write_bytes(content)
    (args.directory / "manifest.json").write_bytes(json_bytes(manifest) + b"\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
