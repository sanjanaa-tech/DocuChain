# DocuChain API

Base URL: `http://127.0.0.1:8000/api`

All endpoints except `health/`, `auth/register/`, `auth/login/`,
`auth/forgot-password/`, `auth/reset-password/`, and `auth/contact/` require
either:

```http
Authorization: Token <token>
```

or an authenticated Django session cookie. `POST /api/auth/login/` now creates
both, so the static frontend can use session cookies (it never stores tokens in
`localStorage`) while token clients keep working. Session writes must also send
the `csrftoken` cookie value in the `X-CSRFToken` header.

Upload requests use `multipart/form-data`. Other requests use JSON.

The static frontend in `GitHub/DocuChain/Frontend` calls a set of
no-trailing-slash URLs with flatter response shapes. Those compatibility
endpoints are documented at the end of this file.

---

## Authentication

### Register

`POST /api/auth/register/`

```json
{
  "email": "alice@example.com",
  "full_name": "Alice Doe",
  "password": "StrongPass123!",
  "password_confirm": "StrongPass123!"
}
```

Response `201`:

```json
{
  "token": "9944b09199c62bcf9418ad846dd0e4bbdfc6ee4b",
  "user": {
    "id": 1,
    "email": "alice@example.com",
    "full_name": "Alice Doe",
    "role": "user",
    "is_staff": false,
    "phone": "",
    "bio": "",
    "avatar_url": null,
    "job_title": "",
    "organization": "",
    "location": "",
    "website": "",
    "profile_completed": false,
    "date_joined": "2026-12-11T14:20:00+0530"
  }
}
```

### Login

`POST /api/auth/login/`

```json
{
  "email": "alice@example.com",
  "password": "StrongPass123!"
}
```

Returns the same `{ token, user }` shape. The response also sets the Django
session cookie (`sessionid`) and a `csrftoken` cookie for browser clients.

### Logout

`POST /api/auth/logout/`

Deletes the current token.

### Profile

- `GET /api/auth/me/`
- `PATCH /api/auth/me/` with any of `full_name`, `phone`, `bio`, `job_title`,
  `organization`, `location`, `website`

`email`, `role`, `is_staff`, and `profile_completed` are read-only.

### Profile setup

`POST /api/auth/profile/setup/` (`multipart/form-data` when uploading an avatar)

```json
{
  "full_name": "Alice Doe",
  "phone": "+91 90000 00000",
  "bio": "Digital archivist",
  "job_title": "Archivist",
  "organization": "DocuChain",
  "location": "Kolkata",
  "website": "https://example.com"
}
```

`full_name` is required; every other field is optional. The first successful
call marks `profile_completed` as `true`.

### Avatar

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/auth/profile/avatar/` | Download my avatar (404 if unset) |
| `POST` | `/api/auth/profile/avatar/` | Upload/replace avatar (`avatar` field, max 2 MB) |
| `DELETE` | `/api/auth/profile/avatar/` | Remove my avatar |

Allowed formats: JPG, PNG, WEBP, GIF. Replacing an avatar deletes the old file.

### Change password

`POST /api/auth/change-password/`

```json
{
  "old_password": "StrongPass123!",
  "new_password": "EvenStronger456!",
  "confirm_password": "EvenStronger456!"
}
```

### Forgot password

`POST /api/auth/forgot-password/`

```json
{ "email": "alice@example.com" }
```

Always returns `200` so the endpoint cannot be used to discover registered
emails. If the account exists, an email is sent with a link to
`{FRONTEND_URL}/forgot-password.html?uid=...&token=...`.

### Reset password

`POST /api/auth/reset-password/`

```json
{
  "uid": "MQ",
  "token": "c9s8...",
  "new_password": "BrandNewPass789!",
  "confirm_password": "BrandNewPass789!"
}
```

On success all existing auth tokens for the user are deleted, so they must log
in again.

### Contact

`POST /api/auth/contact/` (public; attaches the user when authenticated)

```json
{
  "name": "Visitor",
  "email": "visitor@example.com",
  "subject": "Pricing question",
  "message": "Do you offer a team plan?"
}
```

Response `201`:

```json
{ "id": 3, "detail": "Message sent successfully." }
```

### Contact inbox (admin only)

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/auth/contact-messages/` | List messages (search + ordering) |
| `GET` | `/api/auth/contact-messages/{id}/` | Message detail |
| `PATCH` | `/api/auth/contact-messages/{id}/` | Update `status`: `new`, `read`, `replied` |

Admins are users with `role="admin"` (or Django staff/superusers).

### Find users to share with

`GET /api/auth/users/?search=bob`

Returns at most 10 active users, excluding the current user.

---

## Folders

Owner-only. Folders can be nested with `parent`.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/folders/` | List my folders |
| `POST` | `/api/folders/` | Create folder |
| `GET` | `/api/folders/{id}/` | Folder detail |
| `PATCH` | `/api/folders/{id}/` | Rename / move folder |
| `DELETE` | `/api/folders/{id}/` | Delete an empty folder |

Create:

```json
{
  "name": "Reports",
  "parent": null
}
```

A folder cannot be deleted while it has subfolders or documents.

---

## Documents

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/documents/` | List documents |
| `POST` | `/api/documents/` | Upload a document |
| `GET` | `/api/documents/{id}/` | Document detail |
| `PATCH` | `/api/documents/{id}/` | Update metadata / replace file |
| `DELETE` | `/api/documents/{id}/` | Move to trash |
| `POST` | `/api/documents/{id}/trash/` | Move to trash |
| `POST` | `/api/documents/{id}/restore/` | Restore from trash |
| `DELETE` | `/api/documents/{id}/purge/` | Permanently delete a trashed document |
| `GET` | `/api/documents/{id}/download/` | Download the file |
| `GET` | `/api/documents/{id}/shares/` | List shares (owner only) |
| `POST` | `/api/documents/{id}/shares/` | Share (owner only) |
| `POST` | `/api/documents/{id}/unshare/` | Remove a share (owner only) |
| `GET` | `/api/documents/stats/` | Dashboard counters |
| `POST` | `/api/documents/{id}/verify/` | SHA-256 integrity check |
| `GET` | `/api/documents/{id}/verifications/` | Verification history for one document |

### Upload

`POST /api/documents/` (`multipart/form-data`)

| Field | Required | Notes |
| --- | --- | --- |
| `file` | yes | Max 25 MB by default |
| `title` | no | Defaults to the file name without extension |
| `description` | no | Free text |
| `category` | no | `identity`, `education`, `property`, `medical`, `financial`, `legal`, `employment`, `other` |
| `reference` | no | Free-form reference number |
| `folder` | no | Folder ID; omit for the root |

Response `201`:

```json
{
  "id": 12,
  "owner": {
    "id": 1,
    "email": "alice@example.com",
    "full_name": "Alice Doe"
  },
  "folder": 4,
  "folder_name": "Reports",
  "title": "Quarterly report",
  "description": "Internal report",
  "category": "financial",
  "category_label": "Financial",
  "reference": "INV-2041",
  "file_url": "http://127.0.0.1:8000/api/documents/12/download/",
  "original_name": "report.pdf",
  "file_size": 48213,
  "mime_type": "application/pdf",
  "extension": "pdf",
  "version": 1,
  "sha256": "0c4f3d2e...64-hex-chars...",
  "permission": "owner",
  "shares_count": 0,
  "is_trashed": false,
  "trashed_at": null,
  "created_at": "2026-12-11T14:25:00+0530",
  "updated_at": "2026-12-11T14:25:00+0530"
}
```

`file_url` points to the authenticated download endpoint, not directly to
`/media/`. Use the token header when fetching it.

Every upload (and every file replacement) stores a SHA-256 fingerprint in
`sha256`. That value is the document's blockchain anchor input for Person C.

Replacing `file` increments `version`, changes `sha256`, but old files are not
retained yet.

### List / search / filter

`GET /api/documents/`

| Query parameter | Values | Default |
| --- | --- | --- |
| `scope` | `owned`, `shared`, `all` | `owned` for lists, `all` for detail/actions |
| `trashed` | `true`, `false` | `false` |
| `folder` | folder ID, or `root` | all folders |
| `search` | title, description, original name | â€” |
| `ordering` | `title`, `created_at`, `updated_at`, `file_size` | `-created_at` |
| `page` | page number | 1 |

Examples:

```text
GET /api/documents/?search=invoice&ordering=-created_at
GET /api/documents/?folder=4
GET /api/documents/?scope=shared
GET /api/documents/?trashed=true
```

### Sharing

Share:

`POST /api/documents/{id}/shares/`

```json
{
  "email": "bob@example.com",
  "permission": "view"
}
```

`permission` is `view` or `edit`. Sharing the same user again updates their
permission.

List shares:

`GET /api/documents/{id}/shares/`

Remove a share:

`POST /api/documents/{id}/unshare/`

```json
{
  "share_id": 7
}
```

or

```json
{
  "email": "bob@example.com"
}
```

### Stats

`GET /api/documents/stats/`

```json
{
  "documents": 24,
  "folders": 5,
  "trash": 2,
  "shared_with_me": 3,
  "shared_by_me": 4,
  "storage_used": 18432013,
  "recent_documents": []
}
```

---

## Verification

`POST /api/documents/{id}/verify/`

Checks the document against the SHA-256 fingerprint recorded at upload time.
Send JSON (or an empty body) to verify the stored file. Send
`multipart/form-data` with a `file` field to compare an external copy instead.
An optional `note` is stored with the attempt.

Response `200`:

```json
{
  "id": 5,
  "document": 12,
  "document_title": "Quarterly report",
  "requested_by": {
    "id": 1,
    "email": "alice@example.com",
    "full_name": "Alice Doe"
  },
  "status": "verified",
  "status_label": "Verified",
  "source": "stored_file",
  "source_label": "Stored file",
  "expected_hash": "0c4f3d2e...64-hex-chars...",
  "actual_hash": "0c4f3d2e...64-hex-chars...",
  "file_name": "report.pdf",
  "note": "",
  "blockchain_tx_hash": "",
  "created_at": "2026-12-13T15:10:00+0530"
}
```

Statuses:

| Status | Meaning |
| --- | --- |
| `verified` | The bytes match the stored SHA-256 |
| `tampered` | The bytes no longer match |
| `missing` | No stored hash or the stored file cannot be read |

History:

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/documents/{id}/verifications/` | History for one document |
| `GET` | `/api/verifications/` | History across accessible documents |

`GET /api/verifications/` supports `?document=<id>`, `?status=verified`,
`?status=tampered`, `?status=missing`, `?ordering=-created_at`, and pagination.

Owners and shared users (both `view` and `edit`) can run a verification.
Every attempt creates a `VerificationRecord`, an activity entry, and a
notification. `blockchain_tx_hash` is reserved for Person C's anchoring
module, so verification records can later point at an on-chain transaction.

---

## Notifications

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/notifications/` | My notifications |
| `GET` | `/api/notifications/{id}/` | Notification detail |
| `PATCH` | `/api/notifications/{id}/` | Set `is_read` to `true`/`false` |
| `DELETE` | `/api/notifications/{id}/` | Delete a notification |
| `POST` | `/api/notifications/{id}/mark-read/` | Mark one as read |
| `POST` | `/api/notifications/mark-all-read/` | Mark all as read |
| `GET` | `/api/notifications/unread-count/` | `{ "unread": 3 }` |

List filters: `?is_read=true|false`, `?type=document_shared|verification_passed|verification_failed|verification_missing|system`,
`?ordering=-created_at`, and pagination.

Example item:

```json
{
  "id": 9,
  "type": "verification_failed",
  "type_label": "Verification failed",
  "title": "Document verification failed",
  "message": "\"Quarterly report\" does not match its stored SHA-256 fingerprint.",
  "document": 12,
  "document_title": "Quarterly report",
  "is_read": false,
  "read_at": null,
  "created_at": "2026-12-13T15:10:00+0530"
}
```

Notifications are created when a document is shared with a user and when a
verification finishes (the owner is also notified if someone else's check
fails).

---

## Activity

`GET /api/activity/`

Returns activities performed by the current user and activities on documents
they own. Supports `?ordering=-created_at` and pagination.

Example item:

```json
{
  "id": 19,
  "user": {
    "id": 2,
    "email": "bob@example.com",
    "full_name": "Bob Smith"
  },
  "action": "document_downloaded",
  "action_label": "Document downloaded",
  "document": 12,
  "document_title": "Quarterly report",
  "folder": null,
  "folder_name": null,
  "description": "Downloaded \"Quarterly report\"",
  "created_at": "2026-12-11T14:40:00+0530"
}
```

---

## Permissions

| Role | View / download | Verify | Edit metadata/file | Trash / restore / delete | Manage shares |
| --- | --- | --- | --- | --- | --- |
| Owner | yes | yes | yes | yes | yes |
| Shared `view` | yes | yes | no | no | no |
| Shared `edit` | yes | yes | yes | no | no |
| Other users | no | no | no | no | no |

Folders are always private to their owner.

---

## Pagination and errors

List responses:

```json
{
  "count": 42,
  "next": "http://127.0.0.1:8000/api/documents/?page=2",
  "previous": null,
  "results": []
}
```

Validation error example (`400`):

```json
{
  "email": ["No active DocuChain account uses this email."]
}
```

---

## Frontend compatibility API

The static frontend (`GitHub/DocuChain/Frontend`) talks to the API through
`js/api.js`, which calls **no-trailing-slash** URLs and reads flatter response
shapes than the canonical DRF router. Both sets of endpoints stay available.

Authentication is the Django session cookie (`credentials: "include"`). Write
requests must include `X-CSRFToken` with the value of the `csrftoken` cookie.
Unauthenticated requests return `401`/`403`; they never return an empty list.

| Frontend call | Purpose |
| --- | --- |
| `GET /api/me` | Current user |
| `GET /api/documents?search=&status=&page=&page_size=` | Dashboard table |
| `GET /api/documents/stats` | Stat cards |
| `POST /api/documents` | Upload (multipart) |
| `GET /api/documents/{id}` | `document-details.html` |
| `POST /api/documents/{id}/verify` | `verify.html` |
| `GET /api/verifications?document=&status=` | `verification-history.html` |
| `GET /api/notifications` | Notification popover |
| `POST /api/notifications/read` | Mark all notifications read |
| `GET /api/activity` | Verification activity panel |
| `POST /api/auth/logout` | Sign out (session + token) |

### `GET /api/me`

```json
{
  "id": 1,
  "name": "Alice Doe",
  "full_name": "Alice Doe",
  "email": "alice@example.com",
  "workspace": "Personal workspace",
  "role": "user"
}
```

`workspace` uses the profile organisation when set, otherwise
`"Personal workspace"`.

### Document shape

`GET /api/documents` returns:

```json
{
  "items": [
    {
      "id": 12,
      "name": "Degree Certificate.pdf",
      "file_type": "pdf",
      "size": 2516582,
      "size_label": "2.4 MB",
      "status": "verified",
      "uploaded_at": "2026-12-06T10:30:00+0530",
      "detail_url": "document-details.html?id=12"
    }
  ],
  "total": 9,
  "page": 1,
  "page_size": 8
}
```

`status` is `verified`, `pending`, or `rejected`:

- `verified` — the latest stored-file check matched the fingerprint.
- `rejected` — the latest stored-file check found a mismatch or missing file.
- `pending` — never checked, or the file was replaced after the last check.

`status` and `search` filters are applied before pagination. `page_size` is
capped at 100.

`POST /api/documents` accepts the same multipart fields as the canonical upload
(`file`, `title`, `category`, `reference`, `description`) and enforces the
frontend limit (10 MB by default) plus PDF/PNG/JPG only. The response is the
document shape above plus the canonical document fields. The upload stores the
SHA-256 fingerprint and starts in `pending`.

### `GET /api/documents/stats`

```json
{
  "total": 9,
  "verified": 5,
  "pending": 3,
  "rejected": 1,
  "shared": 4,
  "shared_by_me": 4,
  "shared_with_me": 2
}
```

`shared` is the number of distinct documents the user has shared with others.

### Verify and history

`POST /api/documents/{id}/verify` is the same workflow as the canonical
`/api/documents/{id}/verify/`: send JSON/empty body to check the stored file, or
multipart with `file` to compare an external copy. The response adds
`document_name`, `checked_at`, and `ui_status`
(`verified`/`pending`/`rejected`) to the canonical verification record.

`GET /api/verifications` returns `{items, total, page, page_size}` using the same
verification fields and accepts `document` and `status` filters.

`GET /api/documents/{id}` returns the document shape for
`document-details.html`. Files are still downloaded through the authorised
`/api/documents/{id}/download/` endpoint.

### Notifications and activity

`GET /api/notifications` returns a plain array:

```json
[
  {
    "id": 5,
    "document_name": "Degree Certificate.pdf",
    "message": "was verified successfully.",
    "type": "verified",
    "read": false,
    "created_at": "2026-12-06T10:30:00+0530",
    "time_label": ""
  }
]
```

`type` is `verified`, `pending`, `shared`, or `rejected`. `POST
/api/notifications/read` marks every unread notification read and returns `204`.

`GET /api/activity` returns the same flat array shape for the activity panel.
`document_name` and `message` are sentence fragments; the UI prints the document
name followed by the message.

### Placeholder pages

At the time of writing, `my-documents.html`, `verify.html`,
`document-details.html`, and `verification-history.html` are empty files in the
frontend repository (empty Git blobs). The endpoints above follow `js/api.js`
and `Frontend/DASHBOARD-API.md`; when those pages are implemented they can use
these routes directly. `js/config.js` still has `useMockData: true`; set it to
`false` to make the dashboard call this API.
