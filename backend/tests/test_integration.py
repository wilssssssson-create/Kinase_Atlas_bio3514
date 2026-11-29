"""Integration tests for the checked-in snapshot on an isolated PostgreSQL database."""
import csv
import gzip
import hashlib
import io
import json
import os
import shutil
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg

from kinase.admin import put_user
from kinase.app import create_app
from kinase.atlas import import_atlas
from kinase.ingest import import_snapshot

PREFIX = "/api/v1"
WRITE = {"X-Requested-With": "KinaseAtlas"}
FIXTURE_PASSWORD = "test-password-3514"
SNAPSHOT = Path(__file__).resolve().parents[2] / "data"


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin = os.environ["TEST_ADMIN_DATABASE_URL"]
        cls.web = os.environ["TEST_DATABASE_URL"]
        cls.app = create_app({"TESTING": True, "DATABASE_URL": cls.web, "SECRET_KEY": uuid4().hex})
        cls.users = ["qa_" + uuid4().hex[:12] for _ in range(2)]
        with psycopg.connect(cls.admin) as conn:
            if not conn.info.dbname.endswith("_test"):
                raise ValueError("Use a dedicated database whose name ends in _test")
            for username in cls.users:
                put_user(conn, username, FIXTURE_PASSWORD, False)
            cls.gene_ids = dict(conn.execute("SELECT symbol,id FROM gene WHERE symbol IN ('MAPK1','PDK1','PDPK1')").fetchall())

    @classmethod
    def tearDownClass(cls):
        with psycopg.connect(cls.admin) as conn:
            conn.execute("DELETE FROM gene_set WHERE owner_id IN (SELECT id FROM app_user WHERE username=ANY(%s))",
                         (cls.users,))
            conn.execute("DELETE FROM app_user WHERE username=ANY(%s)", (cls.users,))

    def setUp(self):
        self.client = self.app.test_client()

    def get(self, path, status=200, client=None):
        response = (client or self.client).get(PREFIX + path)
        self.assertEqual(response.status_code, status, response.get_data(as_text=True))
        return response.json

    def request(self, method, path, body=None, status=200, client=None):
        response = (client or self.client).open(PREFIX + path, method=method, json=body, headers=WRITE)
        self.assertEqual(response.status_code, status, response.get_data(as_text=True))
        return response.json

    def login(self, index=0, client=None):
        self.request("POST", "/auth/session", {"username": self.users[index], "password": FIXTURE_PASSWORD}, client=client)

    def new_set(self, name=None):
        return self.request("POST", "/gene-sets", {"name": name or uuid4().hex}, status=201)["id"]

    def add(self, set_id, ids, status=200, client=None):
        return self.request("POST", f"/gene-sets/{set_id}/members", {"gene_ids": ids}, status=status, client=client)

    def snapshot_variant(self, directory, transform):
        directory = Path(directory)
        for name in ("uniprot.tsv", "go-terms.json.gz"):
            shutil.copy(SNAPSHOT / name, directory)
        manifest = json.loads((SNAPSHOT / "manifest.json").read_bytes())
        with gzip.open(SNAPSHOT / "quickgo.jsonl.gz", "rt", encoding="utf-8") as file:
            rows = [json.loads(line) for line in file]
        transform(rows)
        encoded = gzip.compress("".join(json.dumps(row) + "\n" for row in rows).encode(), mtime=0)
        (directory / "quickgo.jsonl.gz").write_bytes(encoded)
        manifest["sha256"]["quickgo.jsonl.gz"] = hashlib.sha256(encoded).hexdigest()
        manifest["counts"]["annotations"] = len(rows)
        manifest["finished_at"] = (datetime.fromisoformat(manifest["finished_at"]) + timedelta(days=1)).isoformat()
        (directory / "manifest.json").write_text(json.dumps(manifest))
        return directory

    def test_01_snapshot_size(self):
        summary = self.get("/summary")
        self.assertEqual([summary[k] for k in ("proteins", "genes", "annotations", "terms", "negative_annotations")],
                         [625, 624, 49625, 3960, 50])

    def test_02_ambiguous_alias(self):
        found = self.get("/genes?q=pdk1&species=9606")
        self.assertEqual({gene["symbol"]: gene["accessions"] for gene in found["items"]},
                         {"PDK1": ["Q15118"], "PDPK1": ["O15530"]})

    def test_03_identifiers_and_combined_filters(self):
        self.assertEqual(self.get("/genes?q=HGNC:6871")["items"][0]["symbol"], "MAPK1")
        self.assertEqual(self.get("/genes?q=P28482")["items"][0]["symbol"], "MAPK1")
        self.assertEqual(self.get("/genes?q=PDK1&go=GO:0004674")["items"][0]["symbol"], "PDPK1")
        self.assertEqual(self.get("/genes?q=PDK1&species=10090")["total"], 0)

    def test_04_empty_result(self):
        self.assertEqual(self.get("/genes?q=nosuchkinase")["items"], [])
        self.assertEqual(self.get("/proteins/Q13670/annotations")["total"], 0)

    def test_05_page_and_validation(self):
        a = self.get("/genes?q=PDK1&page_size=1")
        b = self.get("/genes?q=PDK1&page_size=1&page=2")
        self.assertEqual(a["total"], b["total"])
        self.assertNotEqual(a["items"][0]["id"], b["items"][0]["id"])
        self.assertEqual(self.get("/genes?page_size=101", 400)["error"]["code"], "invalid_parameter")
        self.get("/proteins?go_all=GO:12", 400)

    def test_06_protein_detail(self):
        p = self.get("/proteins/P28482")
        self.assertEqual((p["genes"][0]["symbol"], p["uniprot_version"]), ("MAPK1", "2026_04"))
        self.get("/proteins/A00000", 404)

    def test_07_distinct_evidence(self):
        rows = self.get("/proteins/P28482/annotations?go=GO:0004674")["items"]
        self.assertEqual(len(rows), 8)
        self.assertEqual(len({row["source_key"] for row in rows}), 8)
        mf = self.get("/statistics?aspect=MF&accession=P28482")["items"][0]
        self.assertEqual(mf["protein_count"], 1)
        self.assertGreater(mf["annotation_count"], 8)

    def test_08_negative_and_absent(self):
        path = "/proteins/Q9Y6S9/annotations?go=GO:0004672"
        self.assertEqual(self.get(path + "&polarity=negative")["total"], 3)
        self.assertEqual(self.get(path + "&polarity=positive")["total"], 0)
        self.assertEqual(self.get("/genes?q=Q9Y6S9&go=GO:0004672")["total"], 0)
        self.assertEqual(self.get("/genes?q=Q13670&go=GO:0004672")["total"], 0)

    def test_09_dual_go_and_statistics(self):
        result = self.get("/proteins?go_all=GO:0004674,GO:0005524&page_size=100")
        self.assertEqual(result["total"], 344)
        self.assertEqual(len({row["accession"] for row in result["items"]}), 100)
        for flag, count in [("false", 49575), ("true", 49625)]:
            groups = self.get("/statistics?group=evidence&include_negative=" + flag)["items"]
            self.assertEqual(sum(row["annotation_count"] for row in groups), count)

    def test_10_go_term_lookup(self):
        result = self.get("/go-terms?q=GO:0004674&aspect=MF")
        self.assertEqual(result["items"][0]["go_id"], "GO:0004674")
        self.assertFalse(result["items"][0]["is_obsolete"])

    def test_11_import_trace(self):
        rows = self.get("/import-batches")["items"]
        self.assertEqual(len(rows), 1)
        batch = rows[0]["id"]
        info = self.get(f"/import-batches/{batch}")
        self.assertEqual(info["rejection_count"], 46)
        self.assertEqual(len(info["sources"]), 3)
        result = self.get(f"/import-batches/{batch}/rejections?entity_type=mapping")
        self.assertEqual(result["items"][0]["source_id"], "P12532")
        self.get("/import-batches/9000/rejections", 404)

    def test_12_session(self):
        self.get("/gene-sets", 401)
        self.request("POST", "/auth/session", {"username": self.users[0], "password": "bad"}, 401)
        self.login()
        self.assertEqual(self.get("/auth/session")["username"], self.users[0])
        self.request("DELETE", "/auth/session")
        self.get("/gene-sets", 401)

    def test_13_required_write_header(self):
        self.assertEqual(self.client.post(PREFIX + "/auth/session", json={}).status_code, 403)

    def test_14_creation_rename_unique_and_delete(self):
        self.login()
        name = uuid4().hex
        this = self.new_set(name)
        other = self.new_set()
        self.request("POST", "/gene-sets", {"name": name}, 409)
        self.request("PATCH", f"/gene-sets/{other}", {"name": name}, 409)
        self.request("PATCH", f"/gene-sets/{this}", {"name": name + " edited"})
        self.assertEqual(self.get(f"/gene-sets/{this}")["name"], name + " edited")
        self.add(this, [self.gene_ids["PDK1"]])
        self.request("DELETE", f"/gene-sets/{this}")
        self.get(f"/gene-sets/{this}/members", 404)
        with psycopg.connect(self.admin) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM gene_set_member WHERE set_id=%s", (this,)).fetchone()[0], 0)

    def test_15_member_repeat_and_delete(self):
        self.login()
        this, gene = self.new_set(), self.gene_ids["PDK1"]
        self.assertEqual(self.add(this, [gene, gene])["added"], 1)
        self.assertEqual(self.add(this, [gene])["already_present"], 1)
        self.request("DELETE", f"/gene-sets/{this}/members/{gene}")
        self.assertEqual(self.get(f"/gene-sets/{this}/members")["total"], 0)

    def test_16_bulk_all_or_nothing(self):
        self.login()
        this = self.new_set()
        self.add(this, [self.gene_ids["PDK1"], 99999999], status=422)
        self.add(this, [True], status=400)
        self.assertEqual(self.get(f"/gene-sets/{this}/members")["total"], 0)

    def test_17_owner_isolation(self):
        self.login()
        this = self.new_set()
        stranger = self.app.test_client()
        self.login(1, client=stranger)
        self.get(f"/gene-sets/{this}/members", 403, client=stranger)
        self.add(this, [self.gene_ids["PDK1"]], 403, client=stranger)
        self.get(f"/gene-sets/{this}/comparison?other={this}", 403, client=stranger)

    def test_18_compare_and_export(self):
        self.login()
        a, b = self.new_set(), self.new_set()
        genes = self.gene_ids
        self.add(a, [genes["MAPK1"], genes["PDK1"]])
        self.add(b, [genes["PDK1"], genes["PDPK1"]])
        path = f"/gene-sets/{a}/comparison?other={b}"
        for operation, expected in {
            "intersection": ["PDK1"], "union": ["MAPK1", "PDK1", "PDPK1"],
            "a_minus_b": ["MAPK1"], "b_minus_a": ["PDPK1"],
        }.items():
            result = self.get(path + "&op=" + operation)
            self.assertEqual([row["symbol"] for row in result["items"]], expected)
        response = self.client.get(PREFIX + path + "&op=union&format=csv&page_size=1")
        rows = list(csv.DictReader(io.StringIO(response.get_data(as_text=True).lstrip("\ufeff"))))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1]["accessions"], "Q15118")
        self.assertEqual(rows[1]["source_id"], "HGNC:8809")

    def test_19_concurrent_membership(self):
        self.login()
        this = self.new_set()
        gene = self.gene_ids["MAPK1"]

        def add_in_client(_):
            client = self.app.test_client()
            self.login(client=client)
            return self.add(this, [gene], client=client)["added"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(add_in_client, range(2))), [0, 1])
        self.assertEqual(self.get(f"/gene-sets/{this}/members")["total"], 1)

    def test_20_database_constraints(self):
        with psycopg.connect(self.web) as conn:
            with self.assertRaises(psycopg.errors.InsufficientPrivilege), conn.transaction():
                conn.execute("DELETE FROM protein WHERE accession = 'P28482'")
        with psycopg.connect(self.admin) as conn:
            with self.assertRaises(psycopg.errors.ForeignKeyViolation), conn.transaction():
                conn.execute("DELETE FROM protein WHERE accession = 'P28482'")

    def test_21_idempotent_import(self):
        with psycopg.connect(self.admin) as conn:
            self.assertEqual(import_snapshot(conn, SNAPSHOT)["status"], "unchanged_snapshot")
            self.assertEqual(conn.execute("SELECT count(*) FROM import_batch").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT count(*) FROM annotation").fetchone()[0], 49625)

    def test_22_checksum_failure(self):
        with tempfile.TemporaryDirectory() as temp, psycopg.connect(self.admin) as conn:
            directory = self.snapshot_variant(temp, lambda rows: None)
            with (directory / "quickgo.jsonl.gz").open("ab") as file:
                file.write(b"incorrect")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                import_snapshot(conn, directory)

    def test_23_conflicting_duplicate_rolls_back_batch(self):
        def conflict(rows):
            row = next(row for row in rows if row["geneProductId"] == "UniProtKB:P28482")
            rows.append({**row, "assignedBy": "TEST_ONLY_CONFLICT"})

        with tempfile.TemporaryDirectory() as temp, psycopg.connect(self.admin) as conn:
            directory = self.snapshot_variant(temp, conflict)
            with self.assertRaisesRegex(ValueError, "conflicting records"):
                import_snapshot(conn, directory)
            self.assertEqual(conn.execute("SELECT count(*) FROM import_batch").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT count(*) FROM annotation_revision").fetchone()[0], 0)

    def test_24_change_and_withdrawal_history(self):
        changed, removed = [], []

        def modify(rows):
            matches = [i for i, row in enumerate(rows) if row["geneProductId"] == "UniProtKB:P28482"]
            changed.append(rows[matches[0]]["id"])
            rows[matches[0]] = {**rows[matches[0]], "assignedBy": "TEST_ONLY_REVISION", "reference": None}
            removed.append(rows.pop(matches[1])["id"])
            rows.append(rows[matches[0]].copy())

        with tempfile.TemporaryDirectory() as temp, psycopg.connect(self.admin) as conn:
            directory = self.snapshot_variant(temp, modify)
            with conn.transaction(force_rollback=True):
                batch = import_snapshot(conn, directory)["batch_id"]
                rows = conn.execute("""SELECT a.source_key, r.change_kind, r.previous_payload->>'assigned_by'
                    FROM annotation_revision r JOIN annotation a ON a.id=r.annotation_id
                    WHERE changed_in_batch_id=%s ORDER BY change_kind""", (batch,)).fetchall()
                self.assertEqual([(row[0], row[1]) for row in rows], [(changed[0], "updated"), (removed[0], "withdrawn")])
                self.assertNotEqual(rows[0][2], "TEST_ONLY_REVISION")
                updated = conn.execute("SELECT assigned_by, reference_id FROM current_annotation WHERE source_key=%s",
                                       (changed[0],)).fetchone()
                self.assertEqual(updated, ("TEST_ONLY_REVISION", None))
                self.assertIsNone(conn.execute("SELECT 1 FROM current_annotation WHERE source_key=%s", (removed[0],)).fetchone())
                self.assertEqual(conn.execute("SELECT duplicate_annotations FROM import_batch WHERE id=%s", (batch,)).fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT count(*) FROM import_batch").fetchone()[0], 1)

    def test_25_visualization_alignment_and_bounds(self):
        atlas = self.get("/proteins/P28482/visualization")
        self.assertEqual(atlas["profile"]["length_aa"], 360)
        self.assertEqual(atlas["model"]["model_id"], "AF-P28482-F1")
        self.assertTrue(any((f["kind"], f["start_aa"], f["end_aa"]) == ("active", 149, 149)
                            for f in atlas["features"]))
        self.assertTrue(all(1 <= f["start_aa"] <= f["end_aa"] <= 360 for f in atlas["features"]))
        locus = atlas["loci"][0]
        self.assertEqual((locus["source_id"], locus["chromosome"], locus["strand"]), ("HGNC:6871", "22", -1))
        self.assertEqual((locus["start_bp"], locus["end_bp"], len(locus["exons"])), (21755537, 21867680, 9))
        self.assertTrue(all(locus["start_bp"] <= e["start_bp"] <= e["end_bp"] <= locus["end_bp"] for e in locus["exons"]))
        self.assertEqual(atlas["locations"][0], {"go_id": "GO:0005829", "label": "cytosol", "evidence_count": 87})
        evidence = self.get("/proteins/P28482/annotations?go=GO:0005829&aspect=CC&polarity=positive")
        self.assertEqual(evidence["total"], atlas["locations"][0]["evidence_count"])

    def test_26_structure_delivery_and_missing_location(self):
        with self.client.get(PREFIX + "/proteins/P28482/structure") as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["Content-Encoding"], "gzip")
            content = gzip.decompress(response.get_data())
        self.assertEqual(sum(row.startswith(b"ATOM  ") and row[12:16].strip() == b"CA"
                             for row in content.splitlines()), 360)
        self.get("/proteins/Q13670/structure", 404)
        self.assertEqual(self.get("/proteins/Q13670/visualization")["locations"], [])
        self.assertEqual(self.get("/proteins/P12532/visualization")["loci"], [])

    def test_27_visualization_import_is_idempotent_and_checks_catalogue(self):
        directory = SNAPSHOT / "visual"
        with psycopg.connect(self.admin) as conn:
            batch = conn.execute("SELECT max(id) FROM import_batch").fetchone()[0]
            self.assertEqual(import_atlas(conn, directory, batch)["visualization"], "unchanged_snapshot")
            self.assertEqual(conn.execute("SELECT count(*) FROM protein_feature").fetchone()[0], 10201)
            with self.assertRaisesRegex(ValueError, "does not match"):
                import_atlas(conn, directory, batch + 1)


if __name__ == "__main__":
    unittest.main()
