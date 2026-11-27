"""Stage 3 tests: user-scoped dataset listing, pagination, search, filtering, sorting, detail, and preview."""

import http.cookiejar
import json
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from sqlalchemy import text
from database import SessionLocal, engine
import models

TEST_PORT = 8004
BASE_URL = f"http://127.0.0.1:{TEST_PORT}"


class HttpClient:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf_token = None

    def request(self, method, path, body=None, headers=None):
        req_headers = dict(headers or {})
        data = None
        if isinstance(body, dict):
            data = json.dumps(body).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
        elif isinstance(body, bytes):
            data = body

        if method.upper() not in ("GET", "HEAD", "OPTIONS") and self.csrf_token:
            req_headers.setdefault("X-CSRF-Token", self.csrf_token)

        req = urllib.request.Request(
            f"{BASE_URL}{path}",
            data=data,
            headers=req_headers,
            method=method.upper(),
        )
        try:
            resp = self.opener.open(req, timeout=30)
            raw = resp.read()
            ct = resp.headers.get("Content-Type", "")
            parsed = json.loads(raw.decode("utf-8")) if "application/json" in ct and raw else raw
            return resp.status, resp.headers, parsed
        except urllib.error.HTTPError as err:
            raw = err.read()
            ct = err.headers.get("Content-Type", "")
            parsed = json.loads(raw.decode("utf-8")) if "application/json" in ct and raw else raw
            return err.code, err.headers, parsed


def build_multipart_upload(filename, content_bytes):
    boundary = f"----MgmtTest{uuid.uuid4().hex}"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: text/csv\r\n\r\n"
    ).encode("utf-8") + content_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return boundary, body


class DatasetManagementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with engine.connect() as conn:
            db_name = conn.execute(text("SELECT current_database()")).scalar()
        if db_name != "duplicate_safe_db_test":
            raise RuntimeError(f"Expected duplicate_safe_db_test, got {db_name}")

        cls.created_emails = []
        cls.created_dataset_ids = []
        cls.created_extra_files = []

        cls.server = subprocess.Popen(
            [
                str(BASE_DIR / "venv" / "Scripts" / "python.exe"),
                "-m",
                "uvicorn",
                "backend.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(TEST_PORT),
            ],
            cwd=str(BASE_DIR.parent),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"{BASE_URL}/health", timeout=1) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError("Dataset management test uvicorn server failed to start")

        uid = uuid.uuid4().hex[:8]
        cls.email_a = f"mgmt_a_{uid}@example.com"
        cls.email_b = f"mgmt_b_{uid}@example.com"
        cls.created_emails.extend([cls.email_a, cls.email_b])

        cls.client_a = HttpClient()
        st, _, reg_a = cls.client_a.request(
            "POST",
            "/auth/register",
            {"full_name": "Mgmt User A", "email": cls.email_a, "password": "MgmtPassA!123"},
        )
        if st != 201:
            raise RuntimeError(f"Failed to register User A: {st} {reg_a}")
        cls.client_a.csrf_token = reg_a["user"]["csrf_token"]
        cls.user_a_id = reg_a["user"]["id"]

        cls.client_b = HttpClient()
        st, _, reg_b = cls.client_b.request(
            "POST",
            "/auth/register",
            {"full_name": "Mgmt User B", "email": cls.email_b, "password": "MgmtPassB!123"},
        )
        if st != 201:
            raise RuntimeError(f"Failed to register User B: {st} {reg_b}")
        cls.client_b.csrf_token = reg_b["user"]["csrf_token"]

        # Upload 3 datasets for User A with distinct names and row counts
        sample_specs = [
            (
                "alpha_customers.csv",
                (
                    "customer_id,name,code,notes\n"
                    "00010,Alice,NA,\n"
                    "00020,Bob,N/A,vip\n"
                    "00030,Charlie,C3,active\n"
                ).encode("utf-8"),
            ),
            (
                "beta_orders.csv",
                (
                    "order_id,customer,amount\n"
                    "001,Alice,100\n"
                    "002,Dave,200\n"
                ).encode("utf-8"),
            ),
            (
                "gamma_leads.csv",
                (
                    "lead_id,name,code\n"
                    "009,Zara,NA\n"
                    "010,Eve,C2\n"
                    "011,Frank,C3\n"
                    "012,Grace,C4\n"
                ).encode("utf-8"),
            ),
        ]

        cls.ds_ids = []
        for fname, payload in sample_specs:
            boundary, body = build_multipart_upload(fname, payload)
            st, _, up = cls.client_a.request(
                "POST",
                "/datasets/upload",
                body,
                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            )
            if st != 200:
                raise RuntimeError(f"Upload failed for {fname}: {st} {up}")
            cls.ds_ids.append(up["dataset_id"])
            cls.created_dataset_ids.append(up["dataset_id"])

        # Mark beta_orders as 'processed' and stagger timestamps for deterministic sorting tests
        # Also create 2 synthetic legacy-style datasets owned by User A:
        # 1) CSV file on disk WITHOUT dataset_records (tests legacy CSV fallback)
        # 2) Dataset with stored_file_name=None and NO dataset_records (tests missing-file handling like Dataset 1)
        legacy_csv_name = f"legacy_sim_{uuid.uuid4().hex}.csv"
        legacy_csv_path = BASE_DIR / "uploads" / legacy_csv_name
        legacy_csv_path.write_text(
            "id,zip,flag,note\n"
            "001,00501,NA,\n"
            "002,07002,N/A,legacy_row\n",
            encoding="utf-8",
        )
        cls.created_extra_files.append(legacy_csv_name)

        db = SessionLocal()
        try:
            base_time = datetime.now(timezone.utc) - timedelta(hours=5)
            for idx, ds_id in enumerate(cls.ds_ids):
                ds = db.query(models.Dataset).filter(models.Dataset.id == ds_id).first()
                ds.created_at = base_time + timedelta(minutes=idx * 10)
                if ds.file_name == "beta_orders.csv":
                    ds.status = "processed"

            legacy_csv_ds = models.Dataset(
                user_id=cls.user_a_id,
                dataset_name="legacy_csv_only",
                file_name="legacy_csv_only.csv",
                stored_file_name=legacy_csv_name,
                file_size=legacy_csv_path.stat().st_size,
                row_count=2,
                column_count=4,
                columns_json=["id", "zip", "flag", "note"],
                delimiter=",",
                encoding="utf-8",
                status="uploaded",
                created_at=base_time + timedelta(minutes=40),
            )
            missing_file_ds = models.Dataset(
                user_id=cls.user_a_id,
                dataset_name="legacy_missing_file",
                file_name="legacy_missing_file.csv",
                stored_file_name=None,
                file_size=128,
                row_count=3,
                status="uploaded",
                created_at=base_time + timedelta(minutes=50),
            )
            db.add_all([legacy_csv_ds, missing_file_ds])
            db.flush()
            cls.legacy_csv_ds_id = legacy_csv_ds.id
            cls.missing_file_ds_id = missing_file_ds.id
            cls.created_dataset_ids.extend([legacy_csv_ds.id, missing_file_ds.id])
            db.commit()
        finally:
            db.close()

    @classmethod
    def tearDownClass(cls):
        cls.server.terminate()
        try:
            cls.server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.server.kill()

        db = SessionLocal()
        stored_files = list(cls.created_extra_files)
        try:
            users = (
                db.query(models.User)
                .filter(models.User.email_normalized.in_(cls.created_emails))
                .all()
            )
            user_ids = [u.id for u in users]
            ds_list = (
                db.query(models.Dataset)
                .filter(models.Dataset.user_id.in_(user_ids))
                .all()
            ) if user_ids else []
            ds_ids = list({d.id for d in ds_list}.union(cls.created_dataset_ids))

            if ds_ids:
                for ds in db.query(models.Dataset).filter(models.Dataset.id.in_(ds_ids)).all():
                    if ds.stored_file_name:
                        stored_files.append(ds.stored_file_name)
                db.query(models.DatasetRecord).filter(
                    models.DatasetRecord.dataset_id.in_(ds_ids)
                ).delete(synchronize_session=False)
                db.query(models.ProcessingJob).filter(
                    models.ProcessingJob.dataset_id.in_(ds_ids)
                ).delete(synchronize_session=False)
                db.query(models.Dataset).filter(
                    models.Dataset.id.in_(ds_ids)
                ).delete(synchronize_session=False)

            if user_ids:
                db.query(models.UserSession).filter(
                    models.UserSession.user_id.in_(user_ids)
                ).delete(synchronize_session=False)
                db.query(models.User).filter(
                    models.User.id.in_(user_ids)
                ).delete(synchronize_session=False)

            db.commit()
        finally:
            db.close()

        for fname in set(stored_files):
            fpath = BASE_DIR / "uploads" / fname
            if fpath.exists():
                fpath.unlink()

    def test_01_authentication_required(self):
        anon = HttpClient()
        for path in [
            "/datasets",
            "/datasets?paginated=true",
            f"/datasets/{self.ds_ids[0]}",
            f"/datasets/{self.ds_ids[0]}/preview",
        ]:
            st, _, _ = anon.request("GET", path)
            self.assertEqual(st, 401, f"Expected 401 for unauthenticated {path}")

    def test_02_listing_backward_compat_and_pagination_search_sort(self):
        # Backward-compatible plain array
        st, _, flat = self.client_a.request("GET", "/datasets")
        self.assertEqual(st, 200)
        self.assertIsInstance(flat, list)
        self.assertEqual(len(flat), 5)

        # Paginated page 1 & page 2 (page_size=2)
        st, _, p1 = self.client_a.request(
            "GET", "/datasets?paginated=true&page=1&page_size=2&sort_by=id&sort_dir=asc"
        )
        self.assertEqual(st, 200)
        self.assertEqual(p1["total"], 5)
        self.assertEqual(p1["total_pages"], 3)
        self.assertEqual(len(p1["items"]), 2)

        st, _, p3 = self.client_a.request(
            "GET", "/datasets?paginated=true&page=3&page_size=2&sort_by=id&sort_dir=asc"
        )
        self.assertEqual(st, 200)
        self.assertEqual(len(p3["items"]), 1)

        # Search by name (including SQL wildcard character test)
        st, _, searched = self.client_a.request(
            "GET", "/datasets?paginated=true&search=beta"
        )
        self.assertEqual(st, 200)
        self.assertEqual(searched["total"], 1)
        self.assertEqual(searched["items"][0]["file_name"], "beta_orders.csv")

        st, _, wildcard = self.client_a.request(
            "GET", "/datasets?paginated=true&search=%25"
        )
        self.assertEqual(st, 200)
        self.assertEqual(wildcard["total"], 0)

        # Status filter
        st, _, processed = self.client_a.request(
            "GET", "/datasets?paginated=true&status=processed"
        )
        self.assertEqual(st, 200)
        self.assertEqual(processed["total"], 1)
        self.assertEqual(processed["items"][0]["dataset_name"], "beta_orders")

        # Sorting by row_count desc
        st, _, sorted_desc = self.client_a.request(
            "GET", "/datasets?paginated=true&sort_by=row_count&sort_dir=desc&page_size=10"
        )
        self.assertEqual(st, 200)
        counts = [item["row_count"] for item in sorted_desc["items"]]
        self.assertEqual(counts, sorted(counts, reverse=True))

        # Invalid sort field / sort_dir rejected
        st, _, _ = self.client_a.request(
            "GET", "/datasets?paginated=true&sort_by=password_hash"
        )
        self.assertEqual(st, 400)
        st, _, _ = self.client_a.request(
            "GET", "/datasets?paginated=true&sort_dir=sideways"
        )
        self.assertEqual(st, 400)

    def test_03_dataset_detail_and_preview_sources(self):
        # Detail metadata for uploaded dataset (alpha_customers.csv)
        alpha_id = self.ds_ids[0]
        st, _, detail = self.client_a.request("GET", f"/datasets/{alpha_id}")
        self.assertEqual(st, 200)
        self.assertEqual(detail["dataset_name"], "alpha_customers")
        self.assertEqual(detail["row_count"], 3)
        self.assertEqual(detail["column_count"], 4)
        self.assertEqual(detail["columns"], ["customer_id", "name", "code", "notes"])
        self.assertTrue(detail["has_stored_file"])
        self.assertEqual(detail["stored_record_count"], 3)
        self.assertEqual(detail["duplicate_count"], 0)
        self.assertIsNotNone(detail["sha256_hash"])

        # Preview via dataset_records (page_size=2, page 1 & page 2)
        st, _, prev1 = self.client_a.request(
            "GET", f"/datasets/{alpha_id}/preview?page=1&page_size=2"
        )
        self.assertEqual(st, 200)
        self.assertEqual(prev1["source"], "database")
        self.assertTrue(prev1["preview_available"])
        self.assertEqual(prev1["total"], 3)
        self.assertEqual(prev1["total_pages"], 2)
        self.assertEqual(len(prev1["records"]), 2)
        self.assertEqual(prev1["records"][0]["values"]["customer_id"], "00010")
        self.assertEqual(prev1["records"][0]["values"]["code"], "NA")
        self.assertEqual(prev1["records"][0]["values"]["notes"], "")
        self.assertEqual(prev1["records"][1]["values"]["code"], "N/A")

        # Preview search on cell value (must not match column header 'name' on unrelated rows)
        st, _, prev_search = self.client_a.request(
            "GET", f"/datasets/{alpha_id}/preview?search=charlie"
        )
        self.assertEqual(st, 200)
        self.assertEqual(prev_search["total"], 1)
        self.assertEqual(prev_search["records"][0]["values"]["customer_id"], "00030")

        # Preview via legacy CSV fallback (no dataset_records)
        st, _, leg_prev = self.client_a.request(
            "GET", f"/datasets/{self.legacy_csv_ds_id}/preview?page=1&page_size=1"
        )
        self.assertEqual(st, 200)
        self.assertEqual(leg_prev["source"], "csv_fallback")
        self.assertTrue(leg_prev["preview_available"])
        self.assertEqual(leg_prev["total"], 2)
        self.assertEqual(leg_prev["total_pages"], 2)
        self.assertEqual(leg_prev["records"][0]["values"]["zip"], "00501")
        self.assertEqual(leg_prev["records"][0]["values"]["flag"], "NA")
        self.assertEqual(leg_prev["records"][0]["values"]["note"], "")

        # Graceful missing-file handling (like legacy Dataset 1)
        st, _, miss_detail = self.client_a.request("GET", f"/datasets/{self.missing_file_ds_id}")
        self.assertEqual(st, 200)
        self.assertFalse(miss_detail["has_stored_file"])

        st, _, miss_prev = self.client_a.request("GET", f"/datasets/{self.missing_file_ds_id}/preview")
        self.assertEqual(st, 200)
        self.assertEqual(miss_prev["source"], "unavailable")
        self.assertFalse(miss_prev["preview_available"])
        self.assertEqual(miss_prev["records"], [])
        self.assertIsNotNone(miss_prev["message"])

    def test_04_cross_user_isolation_and_invalid_ids(self):
        # User B sees empty workspace
        st, _, b_list = self.client_b.request("GET", "/datasets?paginated=true")
        self.assertEqual(st, 200)
        self.assertEqual(b_list["total"], 0)
        self.assertEqual(b_list["items"], [])

        # User B forbidden from User A's datasets and legacy datasets 1 & 13
        for forbidden_id in (self.ds_ids[0], self.legacy_csv_ds_id, 1, 13):
            st, _, _ = self.client_b.request("GET", f"/datasets/{forbidden_id}")
            self.assertEqual(st, 403, f"Expected 403 on detail for dataset {forbidden_id}")
            st, _, _ = self.client_b.request("GET", f"/datasets/{forbidden_id}/preview")
            self.assertEqual(st, 403, f"Expected 403 on preview for dataset {forbidden_id}")

        # Non-existent and malformed IDs
        st, _, _ = self.client_a.request("GET", "/datasets/999999")
        self.assertEqual(st, 404)
        st, _, _ = self.client_a.request("GET", "/datasets/999999/preview")
        self.assertEqual(st, 404)
        st, _, _ = self.client_a.request("GET", "/datasets/not-an-int")
        self.assertEqual(st, 422)


if __name__ == "__main__":
    unittest.main(verbosity=2)
