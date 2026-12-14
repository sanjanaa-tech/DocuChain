# DocuChain Backend

Django + Django REST Framework backend for a document management system.

## Current features

- Email/password authentication with DRF token auth
- Register, login, logout, password change, forgot/reset password by email
- Profile setup and editing (bio, phone, job title, organization, location,
  website)
- Avatar upload, replacement, download, and removal
- Contact form with optional signed-in user and staff-only inbox
- Role-based permissions (`user` / `admin`) with reusable `common` permission
  classes
- User lookup for the share dialog
- Folder CRUD (owner-scoped, nested folders, duplicate-name protection)
- Document upload / list / update / download
- SHA-256 fingerprint stored on upload and refreshed on file replacement
- Document verification against the stored fingerprint, including uploaded
  copies (`verified` / `tampered` / `missing`)
- Verification history per document and across all accessible documents
- In-app notifications (shares, verification results) with unread count and
  mark-read actions
- Search (`search`), folder filter, ordering and pagination
- Soft delete (trash), restore, and permanent delete
- Per-document sharing with `view` and `edit` permissions
- Activity log for uploads, updates, downloads, sharing, trash and folder changes
- Dashboard statistics endpoint
- Private file downloads through an authenticated endpoint
- CORS setup for a separate frontend dev server

API details: [API.md](API.md)

## Requirements

- Python 3.11+
- MySQL 8

## Setup

```powershell
cd C:\Users\ADMIN\Desktop\Doc_Chain
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and update the values:

```powershell
Copy-Item .env.example .env
```

Start MySQL, then run migrations:

```powershell
# Run PowerShell as Administrator if the service is stopped
Start-Service MySQL80

.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py createsuperuser
.\venv\Scripts\python.exe manage.py runserver
```

The API is available at `http://127.0.0.1:8000/api/`.
Django admin is at `http://127.0.0.1:8000/admin/`.

## Environment variables

| Variable | Purpose | Default |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Django signing key | insecure dev key |
| `DJANGO_DEBUG` | Debug mode | `True` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hosts | `localhost,127.0.0.1` |
| `DB_ENGINE` | `mysql` or `sqlite` | `mysql` |
| `DB_NAME` | Database name | `docuchain_db` |
| `DB_USER` | MySQL user | `root` |
| `DB_PASSWORD` | MySQL password | empty |
| `DB_HOST` | MySQL host | `localhost` |
| `DB_PORT` | MySQL port | `3306` |
| `CORS_ALLOWED_ORIGINS` | Frontend origin(s) | localhost:3000/5173 |
| `MAX_DOCUMENT_UPLOAD_SIZE` | Max upload bytes | 25 MB |
| `MAX_AVATAR_UPLOAD_SIZE` | Max avatar bytes | 2 MB |
| `FRONTEND_URL` | Base URL used in password-reset links | `http://localhost:5173` |
| `CONTACT_EMAIL` | Contact-form notification recipient | `support@docuchain.local` |
| `EMAIL_BACKEND` | Django email backend | console backend |
| `EMAIL_HOST` / `EMAIL_PORT` | SMTP server | `localhost` / `25` |
| `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` | SMTP credentials | empty |
| `EMAIL_USE_TLS` | Use TLS for SMTP | `False` |
| `DEFAULT_FROM_EMAIL` | Sender address | `DocuChain <no-reply@docuchain.local>` |

The real `.env` file is git-ignored.

## Tests

Tests use a temporary SQLite database and an isolated media folder, so MySQL
does not need to be running for the test suite:

```powershell
$env:DB_ENGINE = "sqlite"
.\venv\Scripts\python.exe manage.py test
```

## Frontend integration

- Base URL: `http://127.0.0.1:8000/api/`
- Auth header: `Authorization: Token <token>`
- Uploads: `multipart/form-data`
- Paginated lists return `{ "count", "next", "previous", "results" }`
- File downloads use the authenticated `file_url`; media files are not exposed
  directly.

## Next steps

- Email verification on registration
- Document version history (currently the version number increments on file
  replacement, but old files are not retained)
- Folder sharing
- Tags, favorites, and full-text search
- S3 / cloud storage for production
- JWT/refresh tokens if the frontend needs them
- API documentation with drf-spectacular / Swagger
