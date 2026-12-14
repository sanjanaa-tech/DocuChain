# Person B — Proof of Work

Project: `C:\Users\ADMIN\Desktop\Doc_Chain`
Date: 14 December 2026
Scope: Documents, upload, verify, verification history, notifications, and
       alignment with the static frontend in `GitHub/DocuChain/Frontend`.

---------------------------------------------------------------------------
1. FILES I ADDED (Person B)
---------------------------------------------------------------------------

core\hashing.py
    SHA-256 helper functions.

core\verification.py
    The verification workflow (compare hashes, save record, notify).

core\migrations\0002_document_sha256_alter_activitylog_action_and_more.py
    Database migration for sha256, VerificationRecord, Notification.

PERSON_B_DEMO_OUTPUT.txt
    Full raw output of the end-to-end demo (258 lines).

---------------------------------------------------------------------------
2. FILES I MODIFIED (Person B)
---------------------------------------------------------------------------

core\models.py          Document.sha256, VerificationRecord, Notification
core\serializers.py     sha256, verification and notification serializers
core\views.py           verify endpoint, history endpoints, notifications
core\urls.py            /verifications/ and /notifications/ routes
core\permissions.py     IsDocumentVerificationAccess
core\tests.py           19 tests for Person B
API.md                  API contract for the new endpoints
README.md               feature list

---------------------------------------------------------------------------
3. DATABASE MIGRATIONS (MySQL) — APPLIED
---------------------------------------------------------------------------

Command:
    .\venv\Scripts\python.exe manage.py showmigrations core accounts

Output:
    core
     [X] 0001_initial
     [X] 0002_document_sha256_alter_activitylog_action_and_more
    accounts
     [X] 0001_initial
     [X] 0002_user_avatar_user_bio_user_job_title_user_location_and_more

The [X] means the migration is applied to MySQL.

---------------------------------------------------------------------------
4. TESTS — PASSED
---------------------------------------------------------------------------

Person B test classes:
    core.tests.DocumentVerificationTests
    core.tests.NotificationTests

Result:
    Ran 19 tests in 26.835s
    OK

Full project suite:
    Ran 58 tests in 123.591s
    OK

Test names:
    test_upload_stores_sha256
    test_replacing_file_updates_sha256
    test_verify_stored_file_passes
    test_verify_detects_tampering
    test_verify_missing_file
    test_verify_with_matching_uploaded_copy
    test_verify_with_wrong_uploaded_copy
    test_legacy_document_hash_is_backfilled
    test_verification_requires_authentication
    test_verification_history_is_scoped_to_access
    test_history_filters_by_status_and_document
    test_share_creates_notification_for_recipient
    test_list_only_returns_own_notifications
    test_detail_of_another_users_notification_is_hidden
    test_unread_filter_and_count
    test_mark_read_sets_timestamp
    test_patch_can_toggle_read_state
    test_mark_all_read
    test_delete_own_notification

---------------------------------------------------------------------------
5. SERVER STARTED — HEALTH CHECK
---------------------------------------------------------------------------

Command:
    .\venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000

Request:
    GET http://127.0.0.1:8000/api/health/

Response (HTTP 200):
    {
      "status": "success",
      "message": "DocuChain REST API is working successfully!",
      "project": "DocuChain"
    }

---------------------------------------------------------------------------
6. END-TO-END DEMO OUTPUT (temporary SQLite, real API code)
---------------------------------------------------------------------------

STEP 1 — Upload: SHA-256 stored
    HTTP 201
    title:  Demo contract
    file:   contract.pdf
    sha256: 3ef4f2ab3eea5b04ddddd84fa2ce26a57a7bb1365237ed7b05e52aeb246d25b3

STEP 2 — Verify stored file
    HTTP 200
    status:        verified
    source:        stored_file
    expected_hash: 3ef4f2ab3eea5b04ddddd84fa2ce26a57a7bb1365237ed7b05e52aeb246d25b3
    actual_hash:   3ef4f2ab3eea5b04ddddd84fa2ce26a57a7bb1365237ed7b05e52aeb246d25b3

STEP 3 — Change the file on disk, then verify
    HTTP 200
    status:        tampered
    expected_hash: 3ef4f2ab3eea5b04ddddd84fa2ce26a57a7bb1365237ed7b05e52aeb246d25b3
    actual_hash:   351892315bf1b1a993d78aaca32c6274b2268d0b5fdd6ae035496c6795fb30da

STEP 4 — Verify an original copy uploaded by the user
    HTTP 200
    status:  verified
    source:  uploaded_file
    file:    original-copy.pdf

STEP 5 — Verification history
    HTTP 200
    count: 3
    records:
      3  verified  uploaded_file
      2  tampered  stored_file
      1  verified  stored_file

STEP 6 — Notifications
    HTTP 200
    count: 3
      3  verification_passed
      2  verification_failed
      1  verification_passed

STEP 7 — Unread count
    HTTP 200
    { "unread": 3 }

STEP 8 — Mark all read
    HTTP 200
    { "updated": 3 }

STEP 9 — Unread count again
    HTTP 200
    { "unread": 0 }

Full raw output: PERSON_B_DEMO_OUTPUT.txt

---------------------------------------------------------------------------
7. ENDPOINTS THAT BELONG TO PERSON B
---------------------------------------------------------------------------

Documents:
    GET    /api/documents/
    POST   /api/documents/                 upload + SHA-256
    GET    /api/documents/{id}/
    PATCH  /api/documents/{id}/            replace file + new SHA-256
    DELETE /api/documents/{id}/            trash

Verification:
    POST   /api/documents/{id}/verify/     stored file or uploaded copy
    GET    /api/documents/{id}/verifications/
    GET    /api/verifications/             ?document= &status= &ordering=

Notifications:
    GET    /api/notifications/
    GET    /api/notifications/{id}/
    PATCH  /api/notifications/{id}/        {"is_read": true}
    DELETE /api/notifications/{id}/
    POST   /api/notifications/{id}/mark-read/
    POST   /api/notifications/mark-all-read/
    GET    /api/notifications/unread-count/

---------------------------------------------------------------------------
8. HOW TO RUN IT YOURSELF
---------------------------------------------------------------------------

    cd C:\Users\ADMIN\Desktop\Doc_Chain
    .\venv\Scripts\python.exe manage.py migrate
    .\venv\Scripts\python.exe manage.py runserver

    http://127.0.0.1:8000/api/health/
    http://127.0.0.1:8000/admin/

To repeat the demo:
    $env:DB_ENGINE = "sqlite"
    $env:SQLITE_NAME = "C:\Users\ADMIN\AppData\Local\Temp\opencode\personb_proof.sqlite3"
    .\venv\Scripts\python.exe manage.py migrate
    .\venv\Scripts\python.exe "C:\Users\ADMIN\AppData\Local\Temp\opencode\person_b_demo.py"

---------------------------------------------------------------------------
9. FRONTEND ALIGNMENT (14 December 2026)
---------------------------------------------------------------------------

The static frontend at C:\Users\ADMIN\Documents\GitHub\DocuChain\Frontend
calls no-trailing-slash URLs through js/api.js. The canonical DRF routes stay
unchanged; a thin compatibility layer now serves the exact frontend contract.

Files added:
    core\frontend_views.py
        Session-friendly adapter views (me, documents, stats, detail, verify,
        verification history, notifications, mark-read, activity, logout).
    core\frontend_urls.py
        No-trailing-slash routes mounted before the canonical router.
    core\migrations\0003_document_category_document_reference.py
        Adds Document.category and Document.reference.
    PERSON_B_FRONTEND_DEMO.txt
        Raw output of the live frontend-contract demo.

Files modified:
    core\models.py          Document.category, Document.reference
    core\serializers.py     Dashboard* serializers (name/file_type/size/status/
                            uploaded_at/detail_url, notification and activity
                            type/read/message mapping, verification ui_status)
    core\views.py           (unchanged canonical endpoints)
    accounts\views.py       LoginView now also creates a Django session
    config\urls.py          mounts core.frontend_urls under /api/
    config\settings.py      FRONTEND_MAX_DOCUMENT_UPLOAD_SIZE (10 MB)
    core\tests.py           9 FrontendContractTests
    API.md                  frontend compatibility section

Migration status on MySQL (applied):
    core
     [X] 0001_initial
     [X] 0002_document_sha256_alter_activitylog_action_and_more
     [X] 0003_document_category_document_reference
    accounts
     [X] 0001_initial
     [X] 0002_user_avatar_user_bio_user_job_title_user_location_and_more

Tests:
    core.tests.FrontendContractTests     9 tests    OK
    Full project suite                  67 tests    OK

Frontend endpoints (session cookie + X-CSRFToken):
    GET    /api/me
    GET    /api/documents?search=&status=&page=&page_size=
    GET    /api/documents/stats
    POST   /api/documents                    multipart upload (10 MB, PDF/PNG/JPG)
    GET    /api/documents/{id}
    POST   /api/documents/{id}/verify        stored file or uploaded copy
    GET    /api/verifications               ?document= &status= &page= &page_size=
    GET    /api/notifications
    POST   /api/notifications/read           -> 204
    GET    /api/activity
    POST   /api/auth/logout                  -> 204

Live demo (server on 127.0.0.1:8000, MySQL):
    1.  POST /api/auth/login/                200  (returns token + sessionid + csrftoken)
    2.  GET  /api/me                         200  name/email/workspace
    3.  POST /api/documents                  201  category=education,
                                                  reference=FRONTEND-2026,
                                                  sha256 stored, status=pending
    4.  GET  /api/documents?...              200  {items,total,page,page_size}
    5.  POST /api/documents/3/verify         200  verified / ui_status=verified
    5b. GET  /api/documents/3                200  detail shape
    6.  POST /api/documents/4/verify         200  tampered (wrong uploaded copy)
    6c. POST /api/documents/4/verify         200  tampered (stored file changed)
    7a. GET  /api/documents?status=verified  200  total=1
    7b. GET  /api/documents?status=rejected  200  total=1
    7c. GET  /api/documents/stats            200  total=2, verified=1, rejected=1
    8.  GET  /api/notifications              200  type=verified/rejected, read=false
    9.  POST /api/notifications/read         204
    9b. GET  /api/notifications              200  read=true
    10. GET  /api/activity                   200  flat array, UI types/messages
    11. GET  /api/verifications?document=3   200  {items,total,page,page_size}
    12. POST /api/auth/logout                204
    12b. GET /api/me                         401  session cleared

Raw output: PERSON_B_FRONTEND_DEMO.txt

Known frontend blockers (outside the backend):
    - my-documents.html, verify.html, document-details.html and
      verification-history.html are empty files in the frontend repository
      (empty Git blobs), so there is no page markup or page-specific JS yet.
      The endpoints above follow js/api.js and DASHBOARD-API.md.
    - js/config.js still has useMockData: true. Set it to false to make the
      dashboard/upload pages call the API. That is a frontend change and was
      intentionally not made here.

Repeat the live demo:
    powershell -NoProfile -ExecutionPolicy Bypass -File ^
      "C:\Users\ADMIN\AppData\Local\Temp\opencode\frontend_demo.ps1"
