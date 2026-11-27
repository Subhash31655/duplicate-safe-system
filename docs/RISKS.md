# Phase 4: Risks, Dependencies, Breaking Changes & Open Questions

**Date:** 2026-11-27  
**Mode:** Read-only assessment prior to Phase 5 approval.

---

## 1. Critical Blockers Before Starting Phase 5

1. **Git Baseline & Branch Not Yet Created:**
   - The repo is currently on `main` at commit `8b30a10` with **14 modified files** and **13 untracked files/directories** (`backend/*.py`, `src/DataQuality.jsx`, `backend/uploads/`, `backend/cleaned/`).
   - No `baseline` tag, `complete-project` branch, or `AGENTS.md` exists yet.
   - **Risk:** Starting edits without committing the baseline makes rollback (`git diff` / `git revert`) ambiguous and risks mixing pre-existing work with new changes.
2. **Production vs Copy Database:**
   - `backend/.env` currently connects to `duplicate_safe_db`, which holds existing data (14 datasets, 159 jobs, 1,156 groups, 79,208 `possible_duplicates` rows).
   - **Risk:** Running migrations or tests against `duplicate_safe_db` before creating a `pg_dump` backup and restoring a separate test copy (`duplicate_safe_db_test`) violates Rule 9 and risks corrupting existing capstone data.
3. **`backend/uploads/` and `backend/cleaned/` Not in `.gitignore`:**
   - Running `git add -A` right now would commit existing test CSVs in `backend/uploads/` and `backend/cleaned/` (though none appear to contain secrets, large test files like 50k CSVs would bloat Git).

---

## 2. Technical & Scalability Risks

1. **O(N²) Detection & Database Row Explosion (`possible_duplicates`):**
   - Today `duplicate_detection.py` compares every pair `(i, j)`. Already, Dataset 14 alone created **79,208 rows** in `possible_duplicates` (stored with full `record1_data` & `record2_data` JSON blobs).
   - At 50,000 records, O(N²) is ~1.25 billion comparisons — guaranteed timeout/OOM and gigabytes of DB bloat.
   - **Mitigation:** Multi-key blocking + block size cap + sub-blocking + RapidFuzz batch scoring (`cdist` / `cpdist`) + storing compact pair references (`source_row_id_1`, `source_row_id_2`, `score`, `reason`) instead of duplicating full JSON row payloads per pair.
2. **Skewed 50,000-Record Blocking Hotspots:**
   - Common names/cities (e.g., `"John Smith"` or `"Hyderabad"`) can produce giant blocks whose pairwise comparisons blow up memory/time.
   - **Mitigation:** Enforce `MAX_BLOCK_SIZE` (e.g., 500), automatically subdivide oversized blocks with a secondary key (e.g., email domain, phone prefix, street token), and explicitly record/report any skipped comparisons in job metrics.
3. **Synchronous HTTP Processing & In-Memory Locks:**
   - Long jobs inside FastAPI request handlers block uvicorn workers, lose progress on refresh, and cannot survive restarts (`detection_locks` dict is per-process).
   - **Mitigation:** Separate Python worker (`backend/worker.py`) polling `processing_jobs` via `SELECT ... FOR UPDATE SKIP LOCKED` with heartbeat and partial-result cleanup on retry.
4. **Hardcoded Schema Assumptions in Backend:**
   - `backend/main.py:1011` indexes `["customer_id"]` after merge, crashing on any CSV without a `customer_id` column.
   - `backend/data_quality.py:33` only validates email when column name is literally `"email"`.
   - `pd.read_csv(file_path)` without `dtype=str, keep_default_na=False` strips leading zeros (e.g., zip codes, IDs) and turns `"NA"` into `NaN`.
   - **Mitigation:** Always read CSVs as `dtype=str, keep_default_na=False`, use user-driven column mapping, and remove all hardcoded column names.
5. **Memory & Browser Freezing on Large Datasets:**
   - `GET /datasets/{id}/quality-records` currently returns every row in a single JSON payload, and `DataQuality.jsx` renders all rows in one DOM table. At 50,000 rows this will freeze or crash the browser tab.
   - **Mitigation:** Server-side pagination (`page`, `page_size`, search/filter) on all record, pair, group, and job endpoints.
6. **Data Integrity & Merge Safety Gaps:**
   - `generate-cleaned-bulk` merges all detected groups without per-group approval.
   - `generate-cleaned` merges all groups in the latest job without tracking group-level approval (`DuplicateGroup.status`) or recording lineage, and writes directly to `cleaned_dataset_{id}.csv` without atomic temp-file swap or output validation.
   - Re-running detection leaves old `MergeDiagnostic` / group assumptions disconnected.
   - **Mitigation:** Require explicit group/bulk approval tied to `job_id` + `settings_hash`; run merge in DB transaction; write output to temp file -> validate invariants & source SHA-256 -> `os.replace`.

---

## 3. Schema & Potential Breaking Changes

1. **Additive Schema Evolution:**
   - Existing `processing_jobs`, `duplicate_groups`, `merge_diagnostics`, `merge_results`, `possible_duplicates` have `TIMESTAMP WITHOUT TIME ZONE` in PostgreSQL even though `models.py` declares `DateTime(timezone=True)`. Migration must handle existing columns carefully without dropping data.
   - Adding `user_id` to `datasets` and `processing_jobs` must initially be **nullable** (or backfilled to a default/migrated legacy owner) so existing 14 datasets are not orphaned or rejected by `NOT NULL` constraints.
2. **API Contract Changes:**
   - Once authentication is enabled, all `/datasets/*`, `/duplicate-groups/*`, `/diagnostics/*`, `/dashboard/*` endpoints will require an authenticated user (breaking unauthenticated direct `curl` calls unless authenticated first).
   - `POST /datasets/{id}/detect-duplicates` shifting to async background job returns `{ job_id, status: "queued" }` immediately instead of inline `groups` array (UI will poll `GET /jobs/{job_id}` and then load paginated `GET /datasets/{id}/duplicate-groups`).
   - `POST /duplicate-groups/{id}/repair` must return updated diagnostics (`id`, `recommended_value`, `repair_action`, `rationale`, `status`) so `MergeDiagnostics.jsx` actually receives suggestions.

---

## 4. Security Issues Identified in Existing Code

1. **Zero Authentication & Authorization:** Anyone can hit all API endpoints, upload files, read any dataset, trigger merges, or download CSVs (`App.jsx` auth is purely client-side state).
2. **Unauthenticated & Unbounded File Upload / Download:** `POST /datasets/upload` reads entire file into memory; `FileResponse` / `pd.to_csv` does not sanitize spreadsheet formula injection (`=`, `+`, `-`, `@`).
3. **Verbose Error / Traceback Exposure:** Some endpoints return `f"... {str(error)}"` directly in HTTP 500/400 responses.
4. **Hardcoded `http://127.0.0.1:8000` URLs** across 8 React components and no CSRF/rate-limit protection.
5. **Missing `SECRET_KEY` / Token Config & `.env.example`:** No auth secret exists in `backend/.env` yet.

---

## 5. Open Questions Requiring Your Approval Before Phase 5

Please confirm your preferences on the following before we modify any code:

1. **Git Baseline & Test Database Setup:**
   - Do you want to create the baseline commit (`"Baseline before Antigravity"`), `baseline` tag, `complete-project` branch, `AGENTS.md`, and the `pg_dump` backup + second test database (`duplicate_safe_db_test`) yourself first, OR would you like me to provide the exact commands for you to run (or run the non-destructive Git steps once you confirm)? *(I will not touch `duplicate_safe_db` directly without your backup & confirmation.)*
2. **Ownership of Existing 14 Datasets in Test DB:**
   - When adding `users` and `datasets.user_id`, should existing pre-auth datasets remain assigned to a seeded legacy/demo account or have `user_id = NULL` (hidden from newly registered users so a brand-new user starts with a clean empty workspace)?
3. **Authentication Mechanism (Section 7):**
   - Section 7 recommends **HttpOnly cookies with CSRF protection** (since there is no existing backend token method). Do you approve implementing HttpOnly cookie sessions + CSRF protection (plus rate limiting on `/auth/login`)?
4. **Dataset Deletion (Module 5 / Rule 5):**
   - Module 5 notes *"deleting only if it already exists or I approve"*. Currently there is **no** delete dataset endpoint or UI button. Should we keep delete omitted, or do you approve adding a safe user-owned delete action?
5. **Upload Limits for 50,000 Records (Section 5):**
   - Current upload limit is hardcoded to `10 MB` (`UploadDataset.jsx` & `main.py`). A 50,000-row CSV with ~10 columns can be ~8–15 MB. Do you approve making max file size and max row count configurable via `.env` (e.g., default `50 MB` and `100,000` rows)?
6. **Optional Improvements (Section 11):**
   - Which optional improvements (if any) from `docs/IMPLEMENTATION_PLAN.md` (threshold sliders, quality charts, `.env.example`/setup guide, error CSV export, `pg_trgm`) do you approve implementing *after* the 18 required modules are complete?
