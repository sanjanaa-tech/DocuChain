# DocuChain API

Base URL: `http://127.0.0.1:8000/api`

All endpoints except `health/`, `auth/register/`, and `auth/login/` require:

```http
Authorization: Token <token>
```

Upload requests use `multipart/form-data`. Other requests use JSON.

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

Returns the same `{ token, user }` shape.

### Logout

`POST /api/auth/logout/`

Deletes the current token.

### Profile

- `GET /api/auth/me/`
- `PATCH /api/auth/me/` with `{ "full_name": "New Name" }`

### Change password

`POST /api/auth/change-password/`

```json
{
  "old_password": "StrongPass123!",
  "new_password": "EvenStronger456!",
  "confirm_password": "EvenStronger456!"
}
```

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

### Upload

`POST /api/documents/` (`multipart/form-data`)

| Field | Required | Notes |
| --- | --- | --- |
| `file` | yes | Max 25 MB by default |
| `title` | no | Defaults to the file name without extension |
| `description` | no | Free text |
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
  "file_url": "http://127.0.0.1:8000/api/documents/12/download/",
  "original_name": "report.pdf",
  "file_size": 48213,
  "mime_type": "application/pdf",
  "extension": "pdf",
  "version": 1,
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

Replacing `file` increments `version`, but old files are not retained yet.

### List / search / filter

`GET /api/documents/`

| Query parameter | Values | Default |
| --- | --- | --- |
| `scope` | `owned`, `shared`, `all` | `owned` for lists, `all` for detail/actions |
| `trashed` | `true`, `false` | `false` |
| `folder` | folder ID, or `root` | all folders |
| `search` | title, description, original name | — |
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

| Role | View / download | Edit metadata/file | Trash / restore / delete | Manage shares |
| --- | --- | --- | --- | --- |
| Owner | yes | yes | yes | yes |
| Shared `view` | yes | no | no | no |
| Shared `edit` | yes | yes | no | no |
| Other users | no | no | no | no |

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
