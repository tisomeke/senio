#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
config_file="/server/senio/etc/.env"

if [[ ! -d "$repo_root" || ! -w "$repo_root" ]]; then
	echo "The application checkout must exist and be writable: $repo_root" >&2
	exit 1
fi

if [[ ! -r "$config_file" ]]; then
	echo "Production environment file is missing: $config_file" >&2
	exit 1
fi

if grep -q 'replace_with_' "$config_file" ||
	! grep -qx 'DEBUG=False' "$config_file" ||
	! grep -qx 'SECURE_COOKIES=True' "$config_file" ||
	! grep -qx 'AWS_S3_PUBLIC_ENDPOINT_URL=https://s3.senio.dynv6.net:14443' "$config_file" ||
	! grep -qx 'CSRF_TRUSTED_ORIGINS=https://senio.dynv6.net:14443' "$config_file"
then
	echo "Set unique production secrets and production settings in $config_file." >&2
	exit 1
fi

if ! awk -F= '
	$1 == "MINIO_ROOT_USER" { root_user = $2 }
	$1 == "MINIO_ROOT_PASSWORD" { root_password = $2 }
	$1 == "AWS_ACCESS_KEY_ID" { access_key = $2 }
	$1 == "AWS_SECRET_ACCESS_KEY" { secret_key = $2 }
	END {
		exit !(root_user != "" &&
			root_password != "" &&
			root_user == access_key &&
			root_password == secret_key)
	}
' "$config_file"
then
	echo "Silo credentials must match the AWS storage credentials in $config_file." >&2
	exit 1
fi

if ! command -v docker >/dev/null || ! docker compose version >/dev/null; then
	echo "Docker Engine and the Docker Compose plugin are required." >&2
	exit 1
fi

compose=(
	docker compose
	--project-directory "$repo_root"
	--env-file "$config_file"
	-f "$repo_root/compose.production.yaml"
)

"${compose[@]}" config --quiet
"${compose[@]}" up -d --build db minio
"${compose[@]}" run --rm web python manage.py migrate
"${compose[@]}" up -d --build

printf 'Deployment finished: https://senio.dynv6.net:14443\n'
