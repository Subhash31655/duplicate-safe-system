# Phase 3 Implementation Plan

**Guiding Principles:**
- Preserve the existing React + Vite + FastAPI + PostgreSQL + Pandas + RapidFuzz stack and the existing visual theme/CSS/layout.
- Additive, incremental changes on a dedicated Git branch (`complete-project`) using a **backup/test copy** of PostgreSQL (`duplicate_safe_db_test`).
- Work one module/step at a time: implement -> test -> regression-check earlier modules -> compare UI with baseline screenshots -> commit -> wait for approval.

---

## Step 0: Pre-Execution Safety Setup (User / Pre-Phase 5)
- Commit current working tree to `main`, create `baseline` tag, switch to `complete-project`, back up PostgreSQL via `pg_dump`, restore into a separate test DB, update `backend/.env` to point to the test DB, and add `AGENTS.md` + `.gitignore` rules for `backend/uploads/` and `backend/cleaned/` (without deleting existing uploaded files).

---

## Step 1: Database Migrations (Alembic) & Additive Core Schema
- **Goal:** Introduce Alembic migrations safely around the existing 6 PostgreSQL tables without dropping data.
- **Files to add/change:** `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/versions/0001_baseline.py`, `backend/alembic/versions/0002_additive_core_schema.py`, `backend/models.py`, `backend/database.py` (resolve `.env` path relative to `backend/`).
- **Database changes (additive):**
  - Baseline existing tables: `datasets`, `processing_jobs`, `duplicate_groups`, `merge_diagnostics`, `merge_results`, `possible_duplicates`.
  - Add `users` (`id`, `full_name`, `email`, `email_normalized` unique index after duplicate check, `password_hash`, `is_active`, `created_at`).
  - Add `user_sessions` (or token revocation table) if cookie/session auth is approved.
  - Add nullable `user_id` FK (with index) + `sha256_hash`, `delimiter`, `encoding`, `column_mapping` (JSONB/JSON), `preprocessing_config` (JSON) to `datasets`.
  - Add `dataset_records` (`id`, `dataset_id`, `source_row_id`, `raw_data` JSONB, `normalized_data` JSONB, `is_excluded`, `exclusion_reason`) with `(dataset_id, source_row_id)` unique index so raw values are never overwritten.
  - Add missing FK indexes (`processing_jobs.dataset_id`, `duplicate_groups.dataset_id/job_id`, `merge_diagnostics.duplicate_group_id`, `merge_results.dataset_id/job_id`, `possible_duplicates.dataset_id/job_id`).
  - Extend `processing_jobs` with `user_id`, `stage`, `progress_pct`, `settings_hash`, `settings_json`, `metrics_json`, `error_message`, `attempts`, `heartbeat_at`, `started_at`, `completed_at`, plus a partial unique index preventing duplicate active (`queued`/`running`) jobs per `(dataset_id, job_type, settings_hash)`.
  - Add `candidate_pairs` (or extend `possible_duplicates`), `group_members` / `merge_lineage` (`dataset_id`, `merge_job_id`, `group_id`, `survivor_source_row_id`, `merged_source_row_ids`, `chosen_values`, `approved_by`, `approved_at`).
  - Add `quality_reports` (`dataset_id`, `phase` [`before`/`after`], `completeness`, `uniqueness`, `validity`, `consistency`, `overall_score`, `metrics_json`, `created_at`).
- **Tests:** Run `alembic upgrade head` and `alembic downgrade -1` on the test DB copy; verify existing 14 datasets and 79k+ rows remain intact; run `EXPLAIN ANALYZE` on key queries.
- **Rollback:** `alembic downgrade <prev_rev>`.

## Step 2: Central API Client & Navigation Shell (Modules 1, 2, 18 prep + Sec 6 & 8)
- **Goal:** Replace hardcoded `fetch('http://127.0.0.1:8000/...')` calls with a central API service and add URL routing (`react-router-dom`) while keeping the exact existing UI look, sidebar, colors, and fonts.
- **Files to add/change:** `src/api/client.js`, `src/context/AuthContext.jsx`, `src/App.jsx`, `src/Dashboard.jsx`, `src/NotFound.jsx`, `src/MyDatasets.jsx`, `src/DuplicateDetection.jsx`, `src/MergeResults.jsx`, `src/ProcessingHistory.jsx`, `src/DataQuality.jsx`, `backend/main.py` (clean up duplicate `/dashboard/stats` route and dead code; standardize error envelope).
- **Fix existing ESLint errors** in `DuplicateDetection.jsx`, `MyDatasets.jsx`, `MergeResults.jsx`, `ProcessingHistory.jsx`, `DataQuality.jsx`.
- **Navigation routes:** `/login`, `/signup`, `/dashboard`, `/upload`, `/datasets`, `/datasets/:id/preprocess`, `/datasets/:id/duplicates`, `/datasets/:id/groups/:groupId/diagnostics`, `/datasets/:id/merge`, `/datasets/:id/results`, `/datasets/:id/quality`, `/datasets/:id/history`, plus `*` NotFound page and SPA fallback docs.
- **Tests:** ESLint passes with 0 errors; Vite build succeeds; browser Back/Forward, deep links, and page refresh work without losing route.
- **Rollback:** `git revert <commit>`.

## Step 3: Authentication & User Isolation (Modules 1 & 2)
- **Goal:** Implement real Sign Up, Sign In, Logout, Current User, protected routes, and per-user data scoping.
- **Files to add/change:** `backend/auth.py`, `backend/schemas.py`, `backend/main.py`, `src/App.jsx`, `src/Dashboard.jsx`, `src/api/client.js`.
- **Backend changes:**
  - `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`.
  - Password hashing with `argon2-cffi` (or `bcrypt`), case-insensitive unique email, generic login errors, in-memory/DB login rate limit, strict CORS, `AUTH_SECRET` from `.env`, HttpOnly cookie + CSRF token (pending user confirmation in `RISKS.md`).
  - Ownership checks on every dataset, job, group, diagnostic, and download endpoint.
- **Frontend changes:** Wire `App.jsx` forms to `/auth/register` and `/auth/login` with real error/loading states; restore session via `/auth/me` before redirecting on refresh; display real user name/email in Dashboard profile header.
- **Tests (`pytest`):** Valid/invalid/duplicate-case-insensitive signup; login, wrong password, expired token/session, logout, rate limit, cross-user 403/404 isolation test (User A cannot read User B's datasets/jobs/downloads).
- **Rollback:** `git revert <commit>`.

## Step 4: Background Job Runner & Job Status API (Sec 5)
- **Goal:** Move long-running tasks out of HTTP request handlers into a PostgreSQL-backed worker (`SELECT ... FOR UPDATE SKIP LOCKED`).
- **Files to add/change:** `backend/worker.py`, `backend/jobs.py`, `backend/main.py`.
- **API changes:** `GET /jobs/{job_id}`, `POST /jobs/{job_id}/cancel`, `GET /datasets/{dataset_id}/jobs`.
- **Behavior:** Job states `queued | running | completed | failed | cancelled`; progress %, current stage, heartbeat, stale-job recovery, cleanup of partial results before retry, partial unique index preventing double-click duplicate jobs.
- **Tests (`pytest`):** Concurrent job enqueue returns 409/existing active job; cancel stops job cleanly; simulated worker restart recovers/fails stale jobs safely.
- **Rollback:** `git revert <commit>`.

## Step 5: Dashboard & My Datasets Enhancements (Modules 3 & 5)
- **Goal:** Connect Dashboard KPIs, recent jobs, and My Datasets strictly to the authenticated user with pagination, filtering, sorting, dataset detail/preview, and responsive table layout.
- **Files to change:** `backend/main.py`, `src/Dashboard.jsx`, `src/MyDatasets.jsx`, `src/DatasetDetail.jsx` (reusing existing card/table CSS), `src/Dashboard.css` (only minor overflow wrapper fix if needed without changing theme/layout).
- **API changes:** `GET /dashboard/stats` (single user-scoped endpoint including recent jobs), `GET /datasets` (paginated, filterable, sortable), `GET /datasets/{id}`, `GET /datasets/{id}/preview` (paginated server-side rows).
- **Tests (`pytest` + browser):** Empty/loading/error/populated states; pagination; user isolation; visual check vs Dashboard/MyDatasets baseline screenshots.
- **Rollback:** `git revert <commit>`.

## Step 6: Hardened Dataset Upload & Ingestion (Module 4 & Validation part 1)
- **Goal:** Stream CSV uploads to disk, validate strictly, compute SHA-256, parse as text (`dtype=str`), and bulk-insert into `dataset_records` with permanent `source_row_id`.
- **Files to add/change:** `backend/ingestion.py`, `backend/main.py`, `src/UploadDataset.jsx`.
- **Behavior:** Configurable max file size (default `10 MB`) & max row count (default `1,000` records via `backend/.env`, expandable later after disk-space improvements and larger benchmarks); validate `.csv` extension, UTF-8/UTF-8-BOM encoding, delimiter sniffing/validation, non-empty headers, duplicate column names, empty file, malformed rows (report exact row numbers — never silently drop); count records via `csv.reader`; chunked batched insert into `dataset_records`; record SHA-256 on `datasets`.
- **Tests (`unittest`):** Valid CSV, leading zeros/`"NA"`/`"N/A"`/empty strings preserved as text, empty file, wrong extension, non-UTF-8 encoding, duplicate headers, malformed row numbers, oversized file (`> 10 MB`), over-row limit (`1,001` rows), and `100 / 500 / 1,000`-record upload checks with SHA-256 verification and temp/DB cleanup checks.
- **Rollback:** `git revert <commit>`.

## Step 7: Data Preprocessing & Column Mapping (Module 6)
- **Goal:** Provide user-configurable column mapping (`name`, `email`, `phone`, `address`, `date`, `strong_id`, `other`), normalization (trim, case, collapse whitespace, phone digits/E.164, email lowercase, ISO date parsing), and before/after preview without altering original `raw_data`.
- **Files to add/change:** `backend/preprocessing.py`, `backend/main.py`, `src/PreprocessDataset.jsx` (linked from My Datasets / Dataset Detail, using existing `.module-page` / `.dataset-card` styles).
- **API changes:** `GET /datasets/{id}/preprocessing/preview`, `POST /datasets/{id}/preprocess` (queues/runs preprocessing job writing `normalized_data` to `dataset_records`).
- **Tests (`pytest`):** Verify `raw_data` is 100% unchanged after preprocessing; verify phone, email, date, whitespace, Unicode normalization; test before/after preview pagination.
- **Rollback:** `git revert <commit>`.

## Step 8: Exact & Fuzzy Duplicate Detection + Blocking for 1,000 Records (Modules 7 & 8)
- **Goal:** Replace O(N²) detection with scalable exact hashing and multi-key blocking + RapidFuzz batch scoring.
- **Files to add/change:** `backend/exact_detection.py`, `backend/blocking.py`, `backend/fuzzy_detection.py`, `backend/duplicate_detection.py`, `backend/worker.py`, `backend/main.py`, `src/DuplicateDetection.jsx`.
- **Algorithm:**
  - **Exact:** Raw exact & normalized exact on user-selected columns; unambiguous serialization + SHA-256/hash across the **entire dataset** (not per chunk); skip rows where all selected key fields are empty.
  - **Fuzzy:** Multi-key blocking (normalized email, phone digits, name prefix + city/postal, sorted name tokens, optional phonetic/sorted-neighbourhood) from real mapped columns; skip empty/placeholder keys; cap block size and sub-block large blocks, reporting any skipped comparisons; deduplicate candidate pairs across blocks; use `rapidfuzz.process.cdist` / `cpdist` with `score_cutoff` and field weights (`fuzz.WRatio` / `jaro_winkler_similarity` for names, `token_sort_ratio` for addresses, exact for IDs/normalized email/phone; avoid unchecked `token_set_ratio`); missing values neither match nor mismatch; require minimum evidence; configurable thresholds (default 90+ strong, 75–89 review, <75 non-match).
  - **Job/UI:** Fix broken `onClick` in `DuplicateDetection.jsx`; add column-mapping/threshold controls, 2-second job status polling surviving refresh, stage timings & candidate reduction metrics, server-paginated results.
- **Tests (`pytest`):** Seeded test data generator with ground truth; exact match counts; precision, recall, F1, and blocking recall on labelled synthetic data; missing-value and empty-key guards; Unicode & swapped words.
- **Rollback:** `git revert <commit>`.

## Step 9: Duplicate Group Identification & Anti-Chaining (Module 9)
- **Goal:** Group candidate pairs via Union-Find with anti-chaining cohesion checks, conflict flagging, and group splitting.
- **Files to add/change:** `backend/grouping.py`, `backend/main.py`, `src/DuplicateDetection.jsx`.
- **Behavior:** Union-Find with max-diameter / minimum-pairwise-edge check to prevent A~B, B~C chaining when A≁C; block automatic merge when two records have differing non-empty strong identifiers (`customer_id` / mapped `strong_id`); flag weak/conflicting groups; add `POST /duplicate-groups/{id}/split` and `POST /duplicate-groups/{id}/keep-separate`; invalidate stale approvals whenever detection is re-run.
- **Tests (`pytest`):** Chaining test case (A-B, B-C, A≠C); strong-ID conflict blocking; group split; stale-approval invalidation after rerun.
- **Rollback:** `git revert <commit>`.

## Step 10: Merge Diagnostics, Conflict Identification & Explainable Repair Suggestions (Modules 10, 11, 12)
- **Goal:** Fix diagnostics frequency/UI sync bugs and enrich diagnostics with explainable metrics & rule-based repair suggestions.
- **Files to add/change:** `backend/merge_diagnostics.py`, `backend/automated_repair.py`, `backend/main.py`, `src/MergeDiagnostics.jsx`.
- **Behavior:**
  - Group metrics: group size, per-field similarity scores, match reason, confidence tier, merge risk (`low`/`medium`/`high`).
  - Conflict identification: distinguish empty/missing values from **different non-empty values** across all records in the group (storing full value counts, not deduplicated list).
  - Rule-based explainable repair suggestions: (1) valid format preferred (e.g., valid email/10-digit phone/ISO date), (2) most frequent non-empty value, (3) most complete value, (4) most recent when a reliable date column exists, with human-readable rationale string returned to UI.
  - Fix `POST /repair` response & `MergeDiagnostics.jsx` mapping so suggestions pre-fill cleanly.
- **Tests (`pytest`):** Frequency count accuracy on 3+ row groups; conflict vs missing distinction; format/recency/completeness/frequency tie-breakers; rationale presence.
- **Rollback:** `git revert <commit>`.

## Step 11: Manual Review & Approval Workflow (Module 13)
- **Goal:** Complete human-in-the-loop review for both confirmed groups (`DuplicateGroup`) and possible matches (`PossibleDuplicate`).
- **Files to change:** `backend/main.py`, `src/DuplicateDetection.jsx`, `src/MergeDiagnostics.jsx`.
- **Capabilities:**
  - In `DuplicateDetection.jsx`: wire `Accept` / `Reject` buttons to `PUT /possible-duplicates/{id}/review`, plus `Split` / `Keep Separate` actions on groups, and explicit `Bulk Approve (with preview)` modal/confirmation.
  - In `MergeDiagnostics.jsx`: allow selecting a detected value OR entering an edited custom value (`PUT /diagnostics/{id}/approve`), approving/rejecting the group (`PUT /duplicate-groups/{id}/decision`), and guarding against stale approvals from old detection jobs.
- **Tests (`pytest` + browser):** Accept, edit custom value, reject, split, keep separate, bulk approve with preview; verify unapproved groups remain unmerged.
- **Rollback:** `git revert <commit>`.

## Step 12: Safe Data Merge & Output Validation (Modules 14 & 15)
- **Goal:** Make Safe Data Merge transactional, schema-agnostic (no hardcoded `customer_id`), idempotent, lineage-tracked, and validated.
- **Files to change:** `backend/safe_merge.py`, `backend/cleaned_dataset.py`, `backend/validation.py`, `backend/main.py`, `src/SafeDataMerge.jsx`.
- **Behavior:**
  - Merge only **explicitly approved** groups; leave unapproved/rejected/keep-separate groups untouched with all rows intact.
  - Run inside a DB transaction; record full `merge_lineage` (`source_row_id`, `group_id`, `survivor_source_row_id`, `chosen_values`, `approved_by`, `approved_at`).
  - Write CSV via temporary file -> validate output invariants (`input = output + duplicates_removed + excluded`, every `source_row_id` accounted for exactly once, source file SHA-256 unchanged before and after) -> atomic `os.replace`.
  - Remove hardcoded `customer_id` print crash; make repeated merge requests idempotent/safe; support merge preview endpoint `POST /datasets/{id}/merge-preview` and background merge job for large datasets.
- **Tests (`pytest`):** Approved vs unapproved group merge; repeated merge request; forced failure mid-merge leaves DB & previous output uncorrupted; SHA-256 unchanged; record-count conservation invariant.
- **Rollback:** `git revert <commit>`.

## Step 13: Data Quality Assessment, Before/After Quality Report & Export (Modules 16, 17, 18)
- **Goal:** Implement documented 4-dimension quality scoring (before & after), paginated quality records, formula-injection-safe streaming CSV downloads, and updated PDF/on-screen reports.
- **Files to change:** `backend/data_quality.py`, `backend/quality_pdf.py`, `backend/main.py`, `src/DataQuality.jsx`, `src/MergeResults.jsx`, `src/ProcessingHistory.jsx`.
- **Behavior:**
  - Compute and document 4 dimensions: **Completeness**, **Uniqueness**, **Validity**, **Consistency** (0–100 each + weighted overall), stored in `quality_reports` for `before` (original uploaded dataset) and `after` (post-merge/cleaned dataset).
  - Paginate `/datasets/{id}/quality-records` on server so 1,000+ rows never freeze the browser.
  - Stream cleaned CSV and quality-repaired CSV downloads with spreadsheet formula-injection neutralization (`=`, `+`, `-`, `@` prefixed cleanly on export only, never altering stored DB values).
  - Update `ProcessingHistory.jsx` and `MergeResults.jsx` to support dataset selection from sidebar, show job stages/timings/errors, and link to downloads.
- **Tests (`pytest` + browser):** Hand-calculated quality score check on a small seeded CSV; before vs after comparison; formula-injection test (`=CMD(...)` neutralized in CSV response); PDF generation test; 1,000-row pagination check.
- **Rollback:** `git revert <commit>`.

## Step 14: Integration, Full Testing & Performance Benchmarking (Phases 6–10)
- **Phase 6:** End-to-end integration verification of React + FastAPI + Worker + PostgreSQL.
- **Phase 7:** Full backend/frontend test suite + frontend lint/build + bug-fix pass covering the Section 10 checklist.
- **Phase 8:** Seeded benchmark runs at **100 / 500 / 1,000** records plus a **skewed 1,000** dataset (common names/cities). Record machine specs, stage timings, peak memory, candidate counts, reduction ratio, API latency, and UI responsiveness in `docs/test-results/` (the limit can be increased later after disk-space improvements and successful larger benchmarks).
- **Phase 9:** Full browser verification from a brand-new user account across all 18 modules + Back/Forward/Refresh/NotFound, comparing every page against Phase 1 baseline screenshots.
- **Phase 10:** Write `docs/FINAL_REPORT.md` and pause for final approval before merging `complete-project` into `main`.

---

## Optional Improvements (Section 11 — Implement ONLY After Explicit User Approval)
1. **Threshold & Weight Sliders + Live Match Preview:** Benefit: easier tuning on domain datasets; Effort: Low-Medium; Risk: Low (UI-only over existing settings JSON).
2. **PostgreSQL `pg_trgm` GIN Index Blocking Fallback:** Benefit: faster blocking if dataset limits are expanded later; Effort: Medium; Risk: Medium (requires PostgreSQL `CREATE EXTENSION pg_trgm` privileges).
3. **Interactive Before/After Quality Bar Charts (pure CSS/SVG matching `#1677ed` theme):** Benefit: clearer viva presentation; Effort: Low; Risk: Low.
4. **`.env.example`, `README.md` Setup Guide, & `/health` DB/Worker Readiness Probe:** Benefit: reproducible deployment & viva demo; Effort: Low; Risk: Low.
5. **Audit Log / Exportable Error Report for Malformed Upload Rows:** Benefit: easier debugging of dirty CSVs; Effort: Low; Risk: Low.
