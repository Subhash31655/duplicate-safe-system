"""End-to-end authentication, cookie/CSRF, rate-limit, and user-isolation tests."""

import http.cookiejar
import json
import os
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
import auth
import models

TEST_PORT = 8002
BASE_URL = f"http://127.0.0.1:{TEST_PORT}"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class HttpClient:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar),
            NoRedirect(),
        )
        self.csrf_token = None

    def request(self, method, path, body=None, headers=None, include_csrf=True):
        req_headers = dict(headers or {})
        data = None
        if isinstance(body, dict):
            data = json.dumps(body).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
        elif isinstance(body, bytes):
            data = body

        if include_csrf and method.upper() not in ("GET", "HEAD", "OPTIONS") and self.csrf_token:
            req_headers.setdefault("X-CSRF-Token", self.csrf_token)

        req = urllib.request.Request(
            f"{BASE_URL}{path}",
            data=data,
            headers=req_headers,
            method=method.upper(),
        )
        try:
            resp = self.opener.open(req, timeout=10)
            raw = resp.read()
            ct = resp.headers.get("Content-Type", "")
            parsed = json.loads(raw.decode("utf-8")) if "application/json" in ct and raw else raw
            return resp.status, resp.headers, parsed
        except urllib.error.HTTPError as err:
            raw = err.read()
            ct = err.headers.get("Content-Type", "")
            parsed = json.loads(raw.decode("utf-8")) if "application/json" in ct and raw else raw
            return err.code, err.headers, parsed

    def get_cookie(self, name):
        for cookie in self.jar:
            if cookie.name == name:
                return cookie
        return None


def build_multipart_csv(filename, content_bytes):
    boundary = f"----TestBoundary{uuid.uuid4().hex}"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: text/csv\r\n\r\n"
    ).encode("utf-8") + content_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return boundary, body


class AuthSecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with engine.connect() as conn:
            db_name = conn.execute(text("SELECT current_database()")).scalar()
        if db_name != "duplicate_safe_db_test":
            raise RuntimeError(f"Tests must run only on duplicate_safe_db_test, got {db_name}")

        cls.created_emails = []
        cls.created_dataset_ids = []
        cls.created_stored_files = []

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

        # Wait until /health responds
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"{BASE_URL}/health", timeout=1) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError("Test uvicorn server did not start in time")

    @classmethod
    def tearDownClass(cls):
        cls.server.terminate()
        try:
            cls.server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.server.kill()

        # Clean up only records created by this test suite
        db = SessionLocal()
        try:
            users = (
                db.query(models.User)
                .filter(models.User.email_normalized.in_(cls.created_emails))
                .all()
            )
            user_ids = [u.id for u in users]

            if user_ids:
                ds_list = (
                    db.query(models.Dataset)
                    .filter(models.Dataset.user_id.in_(user_ids))
                    .all()
                )
                ds_ids = list({d.id for d in ds_list}.union(cls.created_dataset_ids))
            else:
                ds_ids = list(cls.created_dataset_ids)

            if ds_ids:
                group_ids = [
                    g.id
                    for g in db.query(models.DuplicateGroup)
                    .filter(models.DuplicateGroup.dataset_id.in_(ds_ids))
                    .all()
                ]
                if group_ids:
                    db.query(models.MergeDiagnostic).filter(
                        models.MergeDiagnostic.duplicate_group_id.in_(group_ids)
                    ).delete(synchronize_session=False)
                db.query(models.DuplicateGroup).filter(
                    models.DuplicateGroup.dataset_id.in_(ds_ids)
                ).delete(synchronize_session=False)
                db.query(models.PossibleDuplicate).filter(
                    models.PossibleDuplicate.dataset_id.in_(ds_ids)
                ).delete(synchronize_session=False)
                db.query(models.MergeResult).filter(
                    models.MergeResult.dataset_id.in_(ds_ids)
                ).delete(synchronize_session=False)
                db.query(models.DatasetRecord).filter(
                    models.DatasetRecord.dataset_id.in_(ds_ids)
                ).delete(synchronize_session=False)
                db.query(models.ProcessingJob).filter(
                    models.ProcessingJob.dataset_id.in_(ds_ids)
                ).delete(synchronize_session=False)
                for ds in db.query(models.Dataset).filter(models.Dataset.id.in_(ds_ids)).all():
                    if ds.stored_file_name:
                        cls.created_stored_files.append(ds.stored_file_name)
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

        for fname in set(cls.created_stored_files):
            fpath = BASE_DIR / "uploads" / fname
            if fpath.exists():
                fpath.unlink()

    def test_full_auth_and_isolation_suite(self):
        # 1. Public health vs protected endpoints when unauthenticated
        anon = HttpClient()
        status, _, body = anon.request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "healthy")

        for path in [
            "/auth/me",
            "/datasets",
            "/dashboard/stats",
            "/datasets/duplicate-counts",
            "/datasets/13/quality-report",
            "/datasets/13/processing-history",
            "/datasets/13/merge-results",
            "/datasets/13/download-cleaned",
        ]:
            st, _, _ = anon.request("GET", path)
            self.assertEqual(st, 401, f"Expected 401 for unauthenticated GET {path}")

        st, _, _ = anon.request("POST", "/datasets/13/detect-duplicates", include_csrf=False)
        self.assertEqual(st, 401)

        # 2. Validation and registration for User A
        uid = uuid.uuid4().hex[:8]
        email_a = f"usera_{uid}@example.com"
        password_a = "TestPassA!123"
        self.created_emails.append(email_a.lower())

        client_a = HttpClient()
        st, _, _ = client_a.request(
            "POST",
            "/auth/register",
            {"full_name": "User A", "email": "not-an-email", "password": password_a},
            include_csrf=False,
        )
        self.assertEqual(st, 400)

        st, headers, reg_a = client_a.request(
            "POST",
            "/auth/register",
            {"full_name": "User A", "email": email_a, "password": password_a},
            include_csrf=False,
        )
        self.assertEqual(st, 201)
        self.assertIn("user", reg_a)
        self.assertNotIn("password", reg_a["user"])
        self.assertNotIn("password_hash", reg_a["user"])
        self.assertFalse(reg_a["user"]["must_change_password"])
        client_a.csrf_token = reg_a["user"]["csrf_token"]

        set_cookie_header = headers.get("Set-Cookie", "")
        self.assertIn("HttpOnly", set_cookie_header)
        self.assertIn("samesite=lax", set_cookie_header.lower())
        cookie_a = client_a.get_cookie(auth.SESSION_COOKIE_NAME)
        self.assertIsNotNone(cookie_a)

        # Duplicate email registration (case-insensitive)
        dup_client = HttpClient()
        st, _, _ = dup_client.request(
            "POST",
            "/auth/register",
            {"full_name": "Dup A", "email": email_a.upper(), "password": password_a},
            include_csrf=False,
        )
        self.assertEqual(st, 409)

        # 3. Newly registered User A sees empty workspace and cannot access legacy dataset 13 or its records
        st, _, ds_a = client_a.request("GET", "/datasets")
        self.assertEqual(st, 200)
        self.assertEqual(ds_a, [])

        st, _, stats_a = client_a.request("GET", "/dashboard/stats")
        self.assertEqual(st, 200)
        self.assertEqual(stats_a["total_datasets"], 0)

        for forbidden_get in [
            "/datasets/13/quality-report",
            "/datasets/13/processing-history",
            "/datasets/13/merge-results",
            "/datasets/13/duplicate-groups",
            "/datasets/13/download-cleaned",
        ]:
            st, _, _ = client_a.request("GET", forbidden_get)
            self.assertEqual(st, 403, f"Expected 403 for User A on {forbidden_get}")

        # Query existing group/diagnostic/possible_duplicate IDs from DB read-only
        db = SessionLocal()
        try:
            existing_group = db.query(models.DuplicateGroup).first()
            existing_diag = db.query(models.MergeDiagnostic).first()
            existing_possible = db.query(models.PossibleDuplicate).first()
        finally:
            db.close()

        if existing_group:
            st, _, _ = client_a.request("POST", f"/duplicate-groups/{existing_group.id}/diagnose")
            self.assertEqual(st, 403)
            st, _, _ = client_a.request("POST", f"/duplicate-groups/{existing_group.id}/repair")
            self.assertEqual(st, 403)
        if existing_diag:
            st, _, _ = client_a.request("PUT", f"/diagnostics/{existing_diag.id}/approve?approved_value=test")
            self.assertEqual(st, 403)
        if existing_possible:
            st, _, _ = client_a.request("PUT", f"/possible-duplicates/{existing_possible.id}/review", {"action": "reject"})
            self.assertEqual(st, 403)

        # 4. CSRF protection checks for User A
        boundary, csv_body = build_multipart_csv(
            "test_users.csv",
            b"name,email,phone\nAlice,alice@example.com,9876543210\nAlice,alice@example.com,9876543210\n",
        )
        # Missing CSRF
        st, _, _ = client_a.request(
            "POST",
            "/datasets/upload",
            csv_body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            include_csrf=False,
        )
        self.assertEqual(st, 403)
        # Wrong CSRF
        st, _, _ = client_a.request(
            "POST",
            "/datasets/upload",
            csv_body,
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "X-CSRF-Token": "wrong-csrf-token",
            },
            include_csrf=False,
        )
        self.assertEqual(st, 403)
        # Disallowed Origin
        st, _, _ = client_a.request(
            "POST",
            "/datasets/upload",
            csv_body,
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "Origin": "https://evil.example",
            },
        )
        self.assertEqual(st, 403)

        # Valid upload + detection for User A
        st, _, up_a = client_a.request(
            "POST",
            "/datasets/upload",
            csv_body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        self.assertEqual(st, 200)
        ds_a_id = up_a["dataset_id"]
        self.created_dataset_ids.append(ds_a_id)

        st, _, det_a = client_a.request("POST", f"/datasets/{ds_a_id}/detect-duplicates")
        self.assertEqual(st, 200)
        self.assertEqual(det_a["duplicate_groups"], 1)

        # 5. User B cannot access User A's dataset or history
        email_b = f"userb_{uid}@example.com"
        password_b = "TestPassB!123"
        self.created_emails.append(email_b.lower())

        client_b = HttpClient()
        st, _, reg_b = client_b.request(
            "POST",
            "/auth/register",
            {"full_name": "User B", "email": email_b, "password": password_b},
            include_csrf=False,
        )
        self.assertEqual(st, 201)
        client_b.csrf_token = reg_b["user"]["csrf_token"]

        st, _, ds_b = client_b.request("GET", "/datasets")
        self.assertEqual(st, 200)
        self.assertEqual(ds_b, [])

        st, _, _ = client_b.request("GET", f"/datasets/{ds_a_id}/processing-history")
        self.assertEqual(st, 403)
        st, _, _ = client_b.request("GET", f"/datasets/{ds_a_id}/duplicate-groups")
        self.assertEqual(st, 403)

        # 6. Logout revokes session server-side; old cookie cannot be replayed
        old_cookie_header = f"{auth.SESSION_COOKIE_NAME}={cookie_a.value}"
        st, _, _ = client_a.request("POST", "/auth/logout")
        self.assertEqual(st, 200)

        replay = HttpClient()
        st, _, _ = replay.request("GET", "/auth/me", headers={"Cookie": old_cookie_header})
        self.assertEqual(st, 401)
        st, _, _ = replay.request("GET", "/datasets", headers={"Cookie": old_cookie_header})
        self.assertEqual(st, 401)

        # 7. Wrong password + login rate limiting (429 after 5 failed attempts)
        rl_client = HttpClient()
        for _ in range(5):
            st, _, err_body = rl_client.request(
                "POST",
                "/auth/login",
                {"email": email_a, "password": "WrongPassword!"},
                include_csrf=False,
            )
            self.assertEqual(st, 401)
            self.assertEqual(err_body["detail"], "Invalid email or password")

        st, rl_headers, _ = rl_client.request(
            "POST",
            "/auth/login",
            {"email": email_a, "password": password_a},
            include_csrf=False,
        )
        self.assertEqual(st, 429)
        self.assertIn("Retry-After", rl_headers)

        # 8. Session expiration test on User B
        db = SessionLocal()
        try:
            user_b = db.query(models.User).filter(models.User.email_normalized == email_b).first()
            sess_b = db.query(models.UserSession).filter(models.UserSession.user_id == user_b.id).first()
            sess_b.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
            db.commit()
        finally:
            db.close()

        st, _, _ = client_b.request("GET", "/auth/me")
        self.assertEqual(st, 401)
        st, _, _ = client_b.request("GET", "/datasets")
        self.assertEqual(st, 401)

        # 9. Legacy admin ownership & first-login must_change_password enforcement
        creds_path = BASE_DIR / ".admin-bootstrap.local"
        if creds_path.exists():
            creds = dict(
                line.strip().split("=", 1)
                for line in creds_path.read_text(encoding="utf-8").splitlines()
                if "=" in line
            )
            admin_client = HttpClient()
            st, _, admin_login = admin_client.request(
                "POST",
                "/auth/login",
                {
                    "email": creds["LEGACY_ADMIN_EMAIL"],
                    "password": creds["LEGACY_ADMIN_TEMP_PASSWORD"],
                },
                include_csrf=False,
            )
            self.assertEqual(st, 200)
            self.assertTrue(admin_login["user"]["must_change_password"])
            admin_client.csrf_token = admin_login["user"]["csrf_token"]
            # Blocked from workspace until password changed
            st, _, _ = admin_client.request("GET", "/datasets")
            self.assertEqual(st, 403)
            # Cleanly log out without consuming the user's one-time password
            st, _, _ = admin_client.request("POST", "/auth/logout")
            self.assertEqual(st, 200)

        # 10. Password-change flow on temporary must_change_password user
        email_c = f"tempadmin_{uid}@example.com"
        temp_pw_c = "TempPassC!123"
        new_pw_c = "NewPassC!456"
        self.created_emails.append(email_c.lower())
        db = SessionLocal()
        try:
            user_c = models.User(
                full_name="Temp Admin",
                email=email_c,
                email_normalized=email_c,
                password_hash=auth.hash_password(temp_pw_c),
                role="admin",
                is_active=True,
                must_change_password=True,
            )
            db.add(user_c)
            db.commit()
        finally:
            db.close()

        client_c = HttpClient()
        st, _, login_c = client_c.request(
            "POST",
            "/auth/login",
            {"email": email_c, "password": temp_pw_c},
            include_csrf=False,
        )
        self.assertEqual(st, 200)
        self.assertTrue(login_c["user"]["must_change_password"])
        client_c.csrf_token = login_c["user"]["csrf_token"]

        st, _, _ = client_c.request("GET", "/datasets")
        self.assertEqual(st, 403)

        st, _, chg = client_c.request(
            "POST",
            "/auth/change-password",
            {"current_password": temp_pw_c, "new_password": new_pw_c},
        )
        self.assertEqual(st, 200)
        self.assertFalse(chg["user"]["must_change_password"])

        st, _, ds_c = client_c.request("GET", "/datasets")
        self.assertEqual(st, 200)
        self.assertEqual(ds_c, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
