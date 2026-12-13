<div align="center">
  
<br>
  
<img src="static/img/logo/logo.svg#gh-light-mode-only" alt="Senio logo" width="260">
<img src="static/img/logo/logo-dark-mode.svg#gh-dark-mode-only" alt="Senio logo" width="260">

# SENIO
Веб-библиотека учебных материалов,
организованных по образовательным программам и
дисциплинам.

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
> *[Read in English](./docs/README.en.md)*

<br>

## Быстрые ссылки

| Документ | О чём |
|---|---|
| [Карта документации](docs/MOC.md) | карта документации и источников истины |
| [Аннотация проекта](docs/annotation.md) | снимок для жюри; может расходиться с текущим планом |
| [План и статус](docs/ROADMAP.md) | MVP, порядок работ и открытые вопросы |
| [Развёртывание](docs/deployment.md) | production-развёртывание через Docker Compose, Caddy и SSH |
| [Дизайн-система](docs/design-system.md) | визуальное направление интерфейса |
| [User Stories](dev-docs/user-stories/US-MOC.md) | карта пользовательских историй |
| [Git Workflow](dev-docs/git-workflow.md) | правила веток, коммитов, Pull Request и ревью |
| [Инструкции для ИИ-агентов](AGENTS.md) | правила и подтверждённое состояние для ИИ-агентов |

<br>

## О проекте
**Senio** — студенческий проект для организации, поиска и обмена учебными материалами.
Студенты смогут быстро искать, просматривать и
скачивать материалы, а также предлагать
собственные для публикации после модерации.

### Ключевые возможности
* **Поиск и фильтры**: быстрый переход по названию, дисциплине и типу.
* **Добавление учебного материала**: страница отправки файла на предварительную модерацию без лишнего трения.
* **Страница материала**: описание, просмотр и скачивание файла.
* **Администрирование**: настройка каталога, проверка публикаций и обработка жалоб.

## Стек технологий
* **Backend**: Python, Django.
* **Frontend**: Django Templates и Vanilla JS. HTMX и Tailwind CSS в коде пока не используются.
* **Развертывание**: Docker.
* **Данные**: PostgreSQL.
* **Хранилище файлов**: S3-совместимое (Silo, форк MinIO), локально в Docker.

## Архитектура

<details>
<summary>Показать архитектуру</summary>

```mermaid
flowchart TB
    subgraph CLIENT["Клиентский уровень"]
        BROWSER["Браузер пользователя<br/>Django Templates · HTMX<br/>Vanilla JS · Tailwind CSS"]
    end

    subgraph PRODUCTION["Production: входной уровень"]
        CADDY["Caddy<br/>HTTPS · Reverse Proxy<br/>Static Files"]
    end

    subgraph BACKEND["Backend: Django"]
        DJANGO["Django Application<br/>Python 3.14 · Gunicorn (production)"]

        ACCOUNTS["accounts<br/>Регистрация · Авторизация<br/>Профиль"]

        CATALOG["catalog<br/>Университеты · Институты<br/>Программы · Дисциплины"]

        MATERIALS["materials<br/>Загрузка · Модерация<br/>Публикация · Жалобы<br/>Просмотр · Скачивание"]

        GENERATION["Question Generation<br/>Генерация тестовых вопросов<br/>Локальный fallback"]
    end

    subgraph STORAGE["Хранение данных"]
        DB[("PostgreSQL 18<br/>Пользователи · Каталог<br/>Метаданные · Жалобы")]
        SILO[("Silo (S3 API)<br/>Файлы учебных материалов")]
        BUCKET["createbucket<br/>Инициализация bucket"]
    end

    AI["Внешний AI Provider<br/>OpenAI-compatible API"]

    subgraph STATIC["Статические файлы"]
        STATIC_VOLUME[("static_data<br/>collectstatic")]
    end

    BROWSER -->|"HTTPS"| CADDY
    CADDY -->|"Динамические запросы"| DJANGO
    CADDY -->|"/static/*"| STATIC_VOLUME

    BROWSER -.->|"Разработка: HTTP :8000"| DJANGO

    DJANGO --> ACCOUNTS
    DJANGO --> CATALOG
    DJANGO --> MATERIALS
    MATERIALS --> GENERATION

    ACCOUNTS --> DB
    CATALOG --> DB
    MATERIALS --> DB

    MATERIALS -->|"Загрузка / Storage API"| SILO
    MATERIALS -.->|"302 Redirect<br/>Подписанный URL"| BROWSER

    BROWSER -->|"Запрос по подписанной ссылке"| CADDY
    CADDY -->|"s3.senio.dynv6.net"| SILO

    BROWSER -.->|"Разработка: localhost:9000"| SILO

    BUCKET -->|"Создание bucket"| SILO

    GENERATION -.->|"Опциональный API-запрос"| AI
```
</details>

## Статус проекта
Проект на ранней стадии. Готовы Django-скелет и Docker-окружение,
каталог образовательных программ в админке, регистрация и вход, форма
загрузки материала, модерация в админке, публичные страницы каталога и
материала, выдача файлов по подписанным ссылкам и подача жалоб.
Публичный каталог `/catalog/` поддерживает поиск и фильтры по типу,
формату, учебному году, курсу, семестру и дисциплине. Реализован сервис
генерации проверочных вопросов по опубликованным материалам дисциплины
(`materials/generation.py`); интерактивного прохождения экзамена пока
нет. Актуальный статус и план — в [ROADMAP](docs/ROADMAP.md).

<details>
<summary>Инструкция по настройке для разработчиков</summary>

### Требования

- Git
- Docker
- Docker Compose

### Локальный запуск

1. Клонируйте репозиторий и перейдите в его директорию.
2. Создайте `.env` из шаблона:

    ```bash
    cp .env.example .env
    ```

3. Сгенерируйте секретный ключ и положите значение в `.env`:

    ```bash
    python3 -c 'import secrets; print(secrets.token_urlsafe(50))'
    ```

> Порт Django в Compose доступен только на loopback хоста. Не публикуйте его напрямую в интернет, пока Django доверяет заголовку `X-Forwarded-Proto`; публичный HTTPS-трафик должен идти через настроенный reverse proxy.

> [!NOTE]
> Развёртывание в production описано в [руководстве по развёртыванию](docs/deployment.md).

4. Соберите образ и запустите приложение:

    ```bash
    docker compose up --build
    ```

5. Примените миграции к базе данных:

    ```bash
    docker compose run --rm web python manage.py migrate
    ```

6. Откройте в браузере [http://localhost:8000](http://localhost:8000).
   Выберите университет, институт и программу в шапке. Кнопка «Перейти в каталог» открывает [учебный план и опубликованные материалы выбранной программы](http://localhost:8000/catalog/).

При успешном запуске отобразится страница Senio.

### Переменные окружения

Шаблон `.env.example` описывает переменные для локального запуска; секреты храните только в локальном `.env`.

- **Django**: `SECRET_KEY`, `DEBUG`, `SECURE_COOKIES`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`.
- **База данных**: `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`.
- **Объектное хранилище (S3/Silo)**: `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `AWS_STORAGE_BUCKET_NAME`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_REGION_NAME`, `AWS_S3_ENDPOINT_URL`, `AWS_S3_PUBLIC_ENDPOINT_URL`, `AWS_QUERYSTRING_EXPIRE`.
- **Генерация вопросов (ИИ)**: `AI_API_BASE_URL`, `AI_API_KEY`, `AI_MODEL`, `AI_TIMEOUT_SECONDS`, `AI_CONTEXT_CHARS`. Провайдер OpenAI-совместимый; если он не настроен, генерация использует локальный резервный алгоритм.

Значения `AWS_ACCESS_KEY_ID` и `AWS_SECRET_ACCESS_KEY` должны совпадать с `MINIO_ROOT_USER` и `MINIO_ROOT_PASSWORD`.

### Административная панель

Админка Django доступна по адресу
http://localhost:8000/admin/. Чтобы войти,
создайте суперпользователя:

```bash
docker compose run --rm web python manage.py createsuperuser
```

Команда запросит имя пользователя, email и пароль. Пароль при вводе не
отображается. После создания войдите в `/admin/` с этими данными:
суперпользователь может управлять каталогом, материалами и жалобами.

Сменить пароль администратора:

```bash
docker compose run --rm web python manage.py changepassword <username>
```

Вместо `<username>` укажите имя пользователя.

### Локальное хранилище файлов (Silo)

Файлы материалов хранятся в S3-совместимом объектном хранилище. Локально
его роль выполняет сервис `minio` в `compose.yaml` — это
[Silo](https://silo.pgsty.com/), форк MinIO от PGSTY с тем же S3 API,
переменными `MINIO_*` и форматом данных.

- S3 API: `http://localhost:9000`, из контейнеров — `http://minio:9000`.
- Веб-консоль: `http://localhost:9001`.
- Логин и пароль: `MINIO_ROOT_USER` и `MINIO_ROOT_PASSWORD` из `.env`.
- Эндпоинт для Django: `AWS_S3_ENDPOINT_URL=http://minio:9000`. Без него
  `django-storages` обращается к настоящему AWS S3 и получает `403`.
- Публичный эндпоинт для ссылок: `AWS_S3_PUBLIC_ENDPOINT_URL`
  (`http://localhost:9000` в шаблоне). По нему подписываются ссылки,
  потому что браузер не может открыть `http://minio:9000`.
- Bucket: `AWS_STORAGE_BUCKET_NAME` из `.env` (в шаблоне —
  `senio-materials`); его создаёт одноразовый сервис `createbucket`
  через `mcli mb --ignore-existing`.
- Данные: volume `minio_data`.

`config/settings.py` включает S3-хранилище для Django, только если задан
`AWS_STORAGE_BUCKET_NAME`. Значения `AWS_ACCESS_KEY_ID` и
`AWS_SECRET_ACCESS_KEY` должны совпадать с `MINIO_ROOT_USER` и
`MINIO_ROOT_PASSWORD`, иначе Django не получит доступ к файлам. Без
`AWS_STORAGE_BUCKET_NAME` приложение работает с локальным файловым
хранилищем, а `createbucket` завершается без создания bucket.

В production `AWS_S3_PUBLIC_ENDPOINT_URL` указывает на `https://s3.senio.dynv6.net:14443`, а операции с хранилищем идут по внутреннему `http://minio:9000`.

Проверка, что хранилище доступно и bucket создан:

```bash
docker compose exec minio sh -c 'mcli alias set local http://127.0.0.1:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" && mcli ls local'
```

> [!NOTE]
> В образе Silo клиент называется `mcli`; `mc` доступен только как
> совместимый симлинк. Команды из документации MinIO нужно вызывать через
> `mcli`.
>
> Конфигурация клиента хранится в `/tmp/.mc` внутри контейнера, поэтому
> alias `local` нужно задавать в каждой команде или в каждом новом
> контейнере. Без alias `mcli` не знает учётные данные и отвечает
> `Access Denied`.

> [!WARNING]
> `docker compose down -v` удаляет volume `minio_data` вместе с
> загруженными файлами, как и `postgres_data` с данными базы.

### Выдача файлов и предпросмотр

Файлы отдаются только для материалов в статусе `published`:

- `/materials/<id>/file/` — скачивание: подписанная ссылка с
  `Content-Disposition: attachment`. Имя скачиваемого файла берётся из названия материала в каталоге и сохраняет расширение файла;
- `/materials/<id>/preview/` — предпросмотр: `inline` для PDF, TXT, JPG и
  PNG; для остальных форматов, включая DOC, DOCX, PPT и PPTX, выдаётся
  скачивание.

Оба маршрута возвращают `302` на подписанный URL и не проксируют файл
через Django. Время жизни ссылки задаёт `AWS_QUERYSTRING_EXPIRE` (по
умолчанию 300 секунд), ответ помечен `Cache-Control: private, no-store`.
Для неопубликованных материалов и несуществующих идентификаторов — `404`.

Проверка, что ссылка подписывается и указывает на локальное хранилище:

```bash
docker compose exec -T web python manage.py shell -c "from django.core.files.storage import default_storage; print(default_storage.url('materials/test.pdf', expire=300))"
```

### Остановка

Нажмите `Ctrl+C` в терминале, где запущено приложение.

### Миграции

Применить миграции к базе данных PostgreSQL:

```bash
docker compose run --rm web python manage.py migrate
```

### Проверка конфигурации Django

```bash
docker compose run --rm web python manage.py check
```

### Линтинг кода

```bash
docker compose run --rm web ruff check .
```

</details>

## Лицензия
[**MIT**](LICENSE)
