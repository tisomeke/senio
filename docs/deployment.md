# Production-развёртывание

Для production используется отдельный `compose.production.yaml`, а не
локальный `compose.yaml`. Django запускается через Gunicorn, Caddy
получает TLS-сертификаты и направляет HTTPS-трафик в приложение. Caddy
также раздаёт собранные static-файлы и проксирует S3 API Silo.
Образы PostgreSQL, Silo, Caddy и Python зафиксированы по immutable digest;
обновляйте их осознанно и вместе с проверкой CI.

## Требования

- сервер с Docker Engine и Docker Compose plugin;
- SSH alias `senio`, настроенный на этот сервер;
- writable-каталоги `/server/senio/app` и `/server/senio/etc` для SSH
  пользователя;
- публичные DNS-записи `senio.dynv6.net` и
  `s3.senio.dynv6.net`, указывающие на адрес сервера;
- доступные извне TCP-порты 80 и 443 для автоматического выпуска TLS
  сертификатов Caddy.

Подготовьте каталоги и владельца на сервере (понадобятся права
администратора):

```bash
sudo install -d -o "$(id -un)" -g "$(id -gn)" -m 750 \
  /server/senio/app /server/senio/etc
```

Установите Docker Engine и Compose plugin по инструкции для ОС сервера.
Добавьте SSH-пользователя в группу `docker`, если это требуется
установкой, затем переподключитесь к серверу. Проверьте:

```bash
ssh senio 'docker --version && docker compose version'
```

Обе DNS-записи должны вести на один и тот же сервер. Если на домене
опубликована IPv6-запись, она также должна вести на сервер и быть
доступна для входящих соединений.

## Production-переменные

Сначала клонируйте репозиторий в `/server/senio/app`, чтобы checkout
оставался управляемым Git:

```bash
git clone <repository-url> /server/senio/app
```

Скопируйте шаблон окружения на сервер и ограничьте доступ к файлу:

```bash
scp deploy/.env.production.example senio:/server/senio/etc/.env
ssh senio 'chmod 600 /server/senio/etc/.env'
```

Отредактируйте `/server/senio/etc/.env` на сервере. Замените
`SECRET_KEY`, пароль базы данных, учётные данные Silo и соответствующие
значения `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` на уникальные
секреты. Ключ AWS должен совпадать с `MINIO_ROOT_USER`, а секретный ключ
— с `MINIO_ROOT_PASSWORD`. Не используйте `.env.example` для production
и не сохраняйте заполненный `.env` в репозитории.

`AWS_S3_PUBLIC_ENDPOINT_URL` должен быть
`https://s3.senio.dynv6.net`, а `ALLOWED_HOSTS` и
`CSRF_TRUSTED_ORIGINS` должны содержать production-домен приложения.
Параметры ИИ можно оставить пустыми, если эта интеграция не используется.

## Деплой и обновление

После того как Git checkout на сервере обновлён, запустите Compose через
SSH:

```bash
ssh senio 'cd /server/senio/app && bash deploy/deploy.sh'
```

Скрипт не передаёт и не обновляет код: он проверяет production
переменные, конфигурацию Compose и Docker, затем собирает и запускает
PostgreSQL и Silo, применяет миграции и запускает приложение с Caddy.
Для обновления сначала обновите checkout по Git, затем повторите запуск:

```bash
ssh senio 'cd /server/senio/app && git pull --ff-only && bash deploy/deploy.sh'
```

Скрипт откажется работать, если production-секреты не заменены,
`DEBUG=False`, `SECURE_COOKIES=True` или S3 endpoint не совпадает с
production-доменом.

После запуска приложение доступно по
[`https://senio.dynv6.net`](https://senio.dynv6.net). Caddy
автоматически получает и продлевает сертификаты, если DNS и входящие
порты настроены верно.

Создать администратора:

```bash
ssh senio 'cd /server/senio/app && docker compose \
  --env-file /server/senio/etc/.env \
  -f compose.production.yaml exec web python manage.py createsuperuser'
```

Данные PostgreSQL, Silo и сертификаты находятся в именованных Docker
volumes. Настройте резервное копирование этих данных отдельно; удаление
volumes приведёт к потере базы данных и загруженных материалов.
