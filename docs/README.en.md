<div align="center">
  
<br>
  
<img src="../static/img/logo/logo.svg#gh-light-mode-only" alt="Senio logo" width="260">
<img src="../static/img/logo/logo-dark-mode.svg#gh-dark-mode-only" alt="Senio logo" width="260">

# SENIO
A web library of educational materials,
organized by educational programs and
disciplines.

<br>

<!-- Информационные ячейки(если будут нужны)
<img src="" height="" />
<img src="" height="" />
<img src="" height="" />
-->

</div>
<div align="center">
<!-- Бейджи -->

<img src="https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white" alt="Python">
<img src="https://img.shields.io/badge/Django-092E20?logo=django&logoColor=white" alt="Django">
<img src="https://img.shields.io/badge/JavaScript-F7DF1E?logo=javascript&logoColor=black" alt="JavaScript">
<img src="https://img.shields.io/badge/HTMX-3366CC?logo=htmx&logoColor=white" alt="HTMX">
<img src="https://img.shields.io/badge/Tailwind_CSS-06B6D4?logo=tailwindcss&logoColor=white" alt="Tailwind CSS">
<img src="https://img.shields.io/badge/Django_Templates-092E20?logo=django&logoColor=white" alt="Django Templates">
<img src="https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white" alt="Docker">
<img src="https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL">

</div>

<br>

> [!TIP]
> *[Read in Russian](../README.md)*

<br>

## Quick links

| Document | Description |
|---|---|
| [Documentation map](MOC.md) | map of documents and sources of truth |
| [Project overview](annotation.md) | snapshot for the jury; may diverge from the current plan |
| [Plan and status](ROADMAP.md) | MVP, work order, and open questions |
| [Deployment](deployment.md) | production deployment via Docker Compose, Caddy, and SSH |
| [Design system](design-system.md) | visual direction of the interface |
| [User Stories](../dev-docs/user-stories/US-MOC.md) | map of user stories |
| [Git Workflow](../dev-docs/git-workflow.md) | rules for branches, commits, Pull Requests, and reviews |
| [AI agent instructions](../AGENTS.md) | rules and confirmed state for AI agents |

<br>

## About the project
**Senio** is a student project for organizing, searching, and sharing educational materials.
Students will be able to quickly search, view, and
download materials, as well as submit
their own materials for publication after moderation.

### Key features
* **Search and filters**: quick navigation by title, discipline, and type.
* **Adding educational materials**: a page for submitting a file for preliminary moderation with minimal friction.
* **Material page**: description, preview, and file download.
* **Administration**: catalog management, publication review, and complaint handling.

## Technology stack
* **Backend**: Python, Django.
* **Frontend**: Django Templates and Vanilla JS. HTMX and Tailwind CSS are not used in the code yet.
* **Deployment**: Docker.
* **Data**: PostgreSQL.
* **File storage**: S3-compatible (Silo, a MinIO fork), locally in Docker.

## Architecture

<details>
<summary>Show architecture</summary>

```mermaid
flowchart TB
    subgraph CLIENT["Client Layer"]
        BROWSER["User Browser<br/>Django Templates · HTMX<br/>Vanilla JS · Tailwind CSS"]
    end

    subgraph PRODUCTION["Production: Edge Layer"]
        CADDY["Caddy<br/>HTTPS · Reverse Proxy<br/>Static Files"]
    end

    subgraph BACKEND["Backend: Django"]
        DJANGO["Django Application<br/>Python 3.14 · Gunicorn (production)"]

        ACCOUNTS["accounts<br/>Registration · Authentication<br/>User Profile"]

        CATALOG["catalog<br/>Universities · Institutes<br/>Programs · Disciplines"]

        MATERIALS["materials<br/>Uploads · Moderation<br/>Publication · Reports<br/>Preview · Downloads"]

        GENERATION["Question Generation<br/>Test Question Generation<br/>Local Fallback"]
    end

    subgraph STORAGE["Data Storage"]
        DB[("PostgreSQL 18<br/>Users · Catalog<br/>Metadata · Reports")]
        SILO[("Silo (S3 API)<br/>Educational Material Files")]
        BUCKET["createbucket<br/>Bucket Initialization"]
    end

    AI["External AI Provider<br/>OpenAI-compatible API"]

    subgraph STATIC["Static Files"]
        STATIC_VOLUME[("static_data<br/>collectstatic")]
    end

    BROWSER -->|"HTTPS"| CADDY
    CADDY -->|"Dynamic Requests"| DJANGO
    CADDY -->|"/static/*"| STATIC_VOLUME

    BROWSER -.->|"Development: HTTP :8000"| DJANGO

    DJANGO --> ACCOUNTS
    DJANGO --> CATALOG
    DJANGO --> MATERIALS
    MATERIALS --> GENERATION

    ACCOUNTS --> DB
    CATALOG --> DB
    MATERIALS --> DB

    MATERIALS -->|"Upload / Storage API"| SILO
    MATERIALS -.->|"302 Redirect<br/>Signed URL"| BROWSER

    BROWSER -->|"Signed URL Request"| CADDY
    CADDY -->|"s3.senio.dynv6.net"| SILO

    BROWSER -.->|"Development: localhost:9000"| SILO

    BUCKET -->|"Create Bucket"| SILO

    GENERATION -.->|"Optional API Request"| AI
```
</details>

## Project status
The project is at an early stage. The Django skeleton and Docker
environment are ready, along with the catalog of educational programs in
the admin, user registration and login, the material upload form,
moderation in the admin, public catalog and material pages, file delivery
via signed URLs, and complaint submission. The public catalog `/catalog/`
supports search and filters by type, format, academic year, course,
semester, and discipline. A service for generating check questions from
published discipline materials is implemented
(`materials/generation.py`); there is no interactive exam yet. See the
[ROADMAP](ROADMAP.md) for the current status and plan.

<details>
<summary>Developer setup instructions</summary>

### Requirements

- Git
- Docker
- Docker Compose

### Local run

1. Clone the repository and navigate to its directory.
2. Create `.env` from the template:

    ```bash
    cp .env.example .env
    ```

3. Generate a secret key and put its value in `.env`:

    ```bash
    python3 -c 'import secrets; print(secrets.token_urlsafe(50))'
    ```

> The Compose web port is bound to the host loopback interface. Do not expose it directly to the internet while Django trusts `X-Forwarded-Proto`; public HTTPS traffic must go through the configured reverse proxy.

> [!NOTE]
> Production deployment is described in the [deployment guide](deployment.md).

4. Build the image and start the application:

    ```bash
    docker compose up --build
    ```

5. Apply database migrations:

    ```bash
    docker compose run --rm web python manage.py migrate
    ```

6. Open [http://localhost:8000](http://localhost:8000) in your browser.
   Choose a university, institute and program in the header, then open the [public catalog](http://localhost:8000/catalog/) to browse its curriculum and published materials.

If the application starts successfully, the Senio page will be displayed.

### Environment variables

The `.env.example` template describes variables for local runs; keep secrets only in the local `.env`.

- **Django**: `SECRET_KEY`, `DEBUG`, `SECURE_COOKIES`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`.
- **Database**: `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`.
- **Object storage (S3/Silo)**: `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `AWS_STORAGE_BUCKET_NAME`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_REGION_NAME`, `AWS_S3_ENDPOINT_URL`, `AWS_S3_PUBLIC_ENDPOINT_URL`, `AWS_QUERYSTRING_EXPIRE`.
- **Question generation (AI)**: `AI_API_BASE_URL`, `AI_API_KEY`, `AI_MODEL`, `AI_TIMEOUT_SECONDS`, `AI_CONTEXT_CHARS`. The provider is OpenAI-compatible; if it is not configured, generation falls back to a local algorithm.

The values of `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` must match `MINIO_ROOT_USER` and `MINIO_ROOT_PASSWORD`.

### Admin panel

The Django admin is available at
http://localhost:8000/admin/. To sign in,
create a superuser:

```bash
docker compose run --rm web python manage.py createsuperuser
```

The command asks for a username, email, and password. The password is not
displayed while typing. Then sign in at `/admin/` with these credentials:
a superuser can manage the catalog, materials, and reports.

Change an administrator password:

```bash
docker compose run --rm web python manage.py changepassword <username>
```

Replace `<username>` with the user name.

### Local file storage (Silo)

Material files live in an S3-compatible object storage. Locally the `minio`
service in `compose.yaml` plays that role: it runs
[Silo](https://silo.pgsty.com/), a MinIO fork by PGSTY with the same S3 API,
`MINIO_*` variables, and data format.

- S3 API: `http://localhost:9000`, from containers — `http://minio:9000`.
- Web console: `http://localhost:9001`.
- Credentials: `MINIO_ROOT_USER` and `MINIO_ROOT_PASSWORD` from `.env`.
- Endpoint for Django: `AWS_S3_ENDPOINT_URL=http://minio:9000`. Without it
  `django-storages` talks to the real AWS S3 and gets `403`.
- Public endpoint for links: `AWS_S3_PUBLIC_ENDPOINT_URL`
  (`http://localhost:9000` in the template). Signed URLs use it because a
  browser cannot open `http://minio:9000`.
- Bucket: `AWS_STORAGE_BUCKET_NAME` from `.env` (the template uses
  `senio-materials`); the one-shot `createbucket` service creates it with
  `mcli mb --ignore-existing`.
- Data: the `minio_data` volume.

`config/settings.py` enables S3 storage for Django only when
`AWS_STORAGE_BUCKET_NAME` is set. `AWS_ACCESS_KEY_ID` and
`AWS_SECRET_ACCESS_KEY` must match `MINIO_ROOT_USER` and
`MINIO_ROOT_PASSWORD`, otherwise Django cannot access files. Without
`AWS_STORAGE_BUCKET_NAME` the application uses local file storage and
`createbucket` exits without creating a bucket.

In production, `AWS_S3_PUBLIC_ENDPOINT_URL` points to `https://s3.senio.dynv6.net:14443`, while storage operations go through the internal `http://minio:9000`.

Check that storage is reachable and the bucket exists:

```bash
docker compose exec minio sh -c 'mcli alias set local http://127.0.0.1:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" && mcli ls local'
```

> [!NOTE]
> The Silo image ships the client as `mcli`; `mc` is only a compatibility
> symlink. MinIO commands from the upstream docs must be run through `mcli`.
>
> The client configuration lives in `/tmp/.mc` inside the container, so the
> `local` alias must be set in every command or in every new container.
> Without the alias `mcli` has no credentials and answers `Access Denied`.

> [!WARNING]
> `docker compose down -v` removes the `minio_data` volume together with
> uploaded files, just like `postgres_data` with database data.

### File delivery and preview

Files are served only for materials with the `published` status:

- `/materials/<id>/file/` — download: a signed URL with
  `Content-Disposition: attachment`. The download uses the material title from the catalog and retains the file extension;
- `/materials/<id>/preview/` — preview: `inline` for PDF, TXT, JPG, and
  PNG; other formats, including DOC, DOCX, PPT, and PPTX, are downloaded.

Both routes return `302` to a signed URL and do not proxy the file through
Django. The link lifetime is set by `AWS_QUERYSTRING_EXPIRE` (300 seconds
by default), and the response is marked `Cache-Control: private, no-store`.
Unpublished materials and unknown identifiers return `404`.

Check that a link is signed and points to the local storage:

```bash
docker compose exec -T web python manage.py shell -c "from django.core.files.storage import default_storage; print(default_storage.url('materials/test.pdf', expire=300))"
```

### Stopping

Press `Ctrl+C` in the terminal where the application is running.

### Migrations

Apply migrations to the PostgreSQL database:

```bash
docker compose run --rm web python manage.py migrate
```

### Checking the Django configuration

```bash
docker compose run --rm web python manage.py check
```

### Code linting

```bash
docker compose run --rm web ruff check .
```

</details>

## License
[**MIT**](../LICENSE)
