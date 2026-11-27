"""Stage 2 tests: streaming CSV upload config, validation, text preservation, and configurable scale benchmarks."""

import hashlib
import http.cookiejar
import json
import os
import subprocess
import sys
import time
import tracemalloc
import unittest
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from sqlalchemy import text
from database import SessionLocal, engine
import models

TEST_PORT = 8003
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
            resp = self.opener.open(req, timeout=120)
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
    boundary = f"----UploadTest{uuid.uuid4().hex}"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: text/csv\r\n\r\n"
    ).encode("utf-8") + content_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return boundary, body


def generate_synthetic_csv_bytes(row_count):
    lines = ["record_id,full_name,email,phone,code,notes\n"]
    for i in range(row_count):
        code = "NA" if i % 3 == 0 else ("N/A" if i % 3 == 1 else f"C{i % 100:03d}")
        notes = "" if i % 2 == 0 else f"Note {i}"
        lines.append(
            f"{i + 1:06d},User {i},user{i}@example.com,98{i % 100000000:08d},{code},{notes}\n"
        )
    return "".join(lines).encode("utf-8")


class UploadStage2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with engine.connect() as conn:
            db_name = conn.execute(text("SELECT current_database()")).scalar()
        if db_name != "duplicate_safe_db_test":
            raise RuntimeError(f"Expected duplicate_safe_db_test, got {db_name}")

        cls.created_emails = []
        cls.created_dataset_ids = []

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
            raise RuntimeError("Upload test uvicorn server failed to start")

        uid = uuid.uuid4().hex[:8]
        cls.email = f"upload_tester_{uid}@example.com"
        cls.created_emails.append(cls.email)
        cls.client = HttpClient()
        st, _, reg = cls.client.request(
            "POST",
            "/auth/register",
            {"full_name": "Upload Tester", "email": cls.email, "password": "UploadPass!123"},
        )
        if st != 201:
            raise RuntimeError(f"Failed to register test user: {st} {reg}")
        cls.client.csrf_token = reg["user"]["csrf_token"]

    @classmethod
    def tearDownClass(cls):
        cls.server.terminate()
        try:
            cls.server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.server.kill()

        db = SessionLocal()
        stored_files = []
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

    def _cleanup_dataset(self, ds_id):
        db = SessionLocal()
        stored_file = None
        try:
            ds = db.query(models.Dataset).filter(models.Dataset.id == ds_id).first()
            if ds:
                stored_file = ds.stored_file_name
            db.query(models.DatasetRecord).filter(
                models.DatasetRecord.dataset_id == ds_id
            ).delete(synchronize_session=False)
            db.query(models.Dataset).filter(models.Dataset.id == ds_id).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()

        if stored_file:
            fpath = BASE_DIR / "uploads" / stored_file
            if fpath.exists():
                fpath.unlink()

    def test_01_upload_config_and_validation_errors(self):
        st, _, cfg = self.client.request("GET", "/datasets/upload-config")
        self.assertEqual(st, 200)
        self.assertEqual(cfg["max_file_size_mb"], 10)
        self.assertEqual(cfg["max_file_size_bytes"], 10 * 1024 * 1024)
        self.assertEqual(cfg["max_rows"], 1000)

        uploads_before = set(os.listdir(BASE_DIR / "uploads"))
        db = SessionLocal()
        try:
            ds_count_before = db.query(models.Dataset).count()
            rec_count_before = db.query(models.DatasetRecord).count()
        finally:
            db.close()

        cases = [
            ("wrong_ext.txt", b"a,b\n1,2\n", "Only CSV files are allowed"),
            ("empty.csv", b"", "empty"),
            ("header_only.csv", b"id,name,email\n", "no data records"),
            ("blank_header.csv", b"id,,email\n1,Alice,a@b.com\n", "empty column name"),
            ("dup_header.csv", b"id,name,name\n1,Alice,Bob\n", "Duplicate column name"),
            ("bad_utf8.csv", b"id,name\n1,\xff\xfe\n", "UTF-8"),
            ("malformed.csv", b"id,name,email\n1,Alice,a@b.com\n2,Bob\n", "line(s): 3"),
        ]

        for fname, payload, expected_substr in cases:
            boundary, body = build_multipart_upload(fname, payload)
            st, _, err = self.client.request(
                "POST",
                "/datasets/upload",
                body,
                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            )
            self.assertEqual(st, 400, f"Expected 400 for {fname}, got {st} {err}")
            self.assertIn(expected_substr.lower(), err["detail"].lower(), f"Case {fname}: {err}")

        uploads_after = set(os.listdir(BASE_DIR / "uploads"))
        self.assertEqual(uploads_before, uploads_after, "Temp/failed upload files leaked in uploads/")
        db = SessionLocal()
        try:
            self.assertEqual(db.query(models.Dataset).count(), ds_count_before)
            self.assertEqual(db.query(models.DatasetRecord).count(), rec_count_before)
        finally:
            db.close()

    def test_02_text_preservation_and_sha256(self):
        csv_bytes = (
            "customer_id,zip_code,code,notes,email\n"
            "00042,00501,NA,,alice@example.com\n"
            "00043,07001,N/A,hello world,bob@example.com\n"
        ).encode("utf-8")
        expected_sha = hashlib.sha256(csv_bytes).hexdigest()

        boundary, body = build_multipart_upload("preserve_text.csv", csv_bytes)
        st, _, res = self.client.request(
            "POST",
            "/datasets/upload",
            body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        self.assertEqual(st, 200, res)
        ds_id = res["dataset_id"]
        self.created_dataset_ids.append(ds_id)

        self.assertEqual(res["row_count"], 2)
        self.assertEqual(res["column_count"], 5)
        self.assertEqual(res["sha256_hash"], expected_sha)

        db = SessionLocal()
        try:
            records = (
                db.query(models.DatasetRecord)
                .filter(models.DatasetRecord.dataset_id == ds_id)
                .order_by(models.DatasetRecord.source_row_id.asc())
                .all()
            )
            self.assertEqual(len(records), 2)
            self.assertEqual(records[0].raw_data["customer_id"], "00042")
            self.assertEqual(records[0].raw_data["zip_code"], "00501")
            self.assertEqual(records[0].raw_data["code"], "NA")
            self.assertEqual(records[0].raw_data["notes"], "")
            self.assertEqual(records[1].raw_data["code"], "N/A")
        finally:
            db.close()

    def test_03_limit_rejections_and_scale_uploads(self):
        uploads_before = set(os.listdir(BASE_DIR / "uploads"))
        db = SessionLocal()
        try:
            ds_count_before = db.query(models.Dataset).count()
            rec_count_before = db.query(models.DatasetRecord).count()
        finally:
            db.close()

        # Reject 1,001 rows
        over_rows = generate_synthetic_csv_bytes(1001)
        boundary, body = build_multipart_upload("over_1000.csv", over_rows)
        st, _, err = self.client.request(
            "POST",
            "/datasets/upload",
            body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        self.assertEqual(st, 400, err)
        self.assertIn("1,000", err["detail"])

        # Reject file > 10 MB
        oversized = b"a,b\n" + (b"1234567890,abcdefghij\n" * 500000)
        boundary, body = build_multipart_upload("over_10mb.csv", oversized)
        st, _, err = self.client.request(
            "POST",
            "/datasets/upload",
            body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        self.assertEqual(st, 400, err)
        self.assertIn("10 MB", err["detail"])

        uploads_after_reject = set(os.listdir(BASE_DIR / "uploads"))
        self.assertEqual(uploads_before, uploads_after_reject)
        db = SessionLocal()
        try:
            self.assertEqual(db.query(models.Dataset).count(), ds_count_before)
            self.assertEqual(db.query(models.DatasetRecord).count(), rec_count_before)
        finally:
            db.close()

        # Test 100, 500, and 1,000 record uploads
        for n_rows in (100, 500, 1000):
            csv_bytes = generate_synthetic_csv_bytes(n_rows)
            expected_sha = hashlib.sha256(csv_bytes).hexdigest()
            boundary, body = build_multipart_upload(f"bench_{n_rows}.csv", csv_bytes)

            tracemalloc.start()
            t0 = time.perf_counter()
            st, _, res = self.client.request(
                "POST",
                "/datasets/upload",
                body,
                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            )
            elapsed = time.perf_counter() - t0
            _, peak_bytes = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            self.assertEqual(st, 200, res)
            ds_id = res["dataset_id"]
            self.assertEqual(res["row_count"], n_rows)
            self.assertEqual(res["sha256_hash"], expected_sha)

            db = SessionLocal()
            try:
                records = (
                    db.query(models.DatasetRecord)
                    .filter(models.DatasetRecord.dataset_id == ds_id)
                    .order_by(models.DatasetRecord.source_row_id.asc())
                    .all()
                )
                self.assertEqual(len(records), n_rows)
                self.assertEqual(records[0].raw_data["record_id"], "000001")
                self.assertEqual(records[0].raw_data["code"], "NA")
                self.assertEqual(records[0].raw_data["notes"], "")
                self.assertEqual(records[1].raw_data["code"], "N/A")
            finally:
                db.close()

            self._cleanup_dataset(ds_id)
            print(
                f"\n[BENCHMARK {n_rows} UPLOAD] size={len(csv_bytes) / 1024:.1f} KB, "
                f"elapsed={elapsed:.3f}s, client_peak_mem={peak_bytes / (1024 * 1024):.2f} MB"
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
