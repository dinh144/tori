#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"

export COMPOSE_PROJECT_NAME=${COMPOSE_PROJECT_NAME:-tori-prod}
backups=${TORI_DEPLOY_DIR:-.tori-deploy}/backups
mkdir -p -- "$backups"
exec 8>"$backups/.lock"
flock 8

temporary=$(mktemp -d -- "$backups/.backup.XXXXXX")
trap 'rm -rf -- "$temporary"' EXIT
compose() {
    docker compose --env-file "${TORI_ENV_FILE:-.env.prod}" -f compose.prod.yaml "$@"
}
# A backup outlives the day, so it must not name addresses: not the ones that count
# attempts, and not the keys that the assistant hides them with.
compose exec -T postgres sh -ec \
    'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --exclude-table-data=assistant_address_keys --exclude-table-data=login_limits' \
    > "$temporary/database.dump"
# After the database: photo files are never changed or removed, so every row has its file.
compose run --rm -T photos -cf - . > "$temporary/photos.tar"
tar -C "$temporary" -cf "$temporary/backup.tar" database.dump photos.tar
backup=$backups/tori-$(date -u +%Y%m%dT%H%M%SZ)-${temporary##*.}.tar
mv -- "$temporary/backup.tar" "$backup"

# Every deployment makes one too. The seven newest stay, and the last one of each of the
# seven newest days, so a busy day does not push out the backups of the week.
export LC_ALL=C
files=("$backups"/tori-*.tar)
count=0 days=0 day=
for (( i = ${#files[@]} - 1; i >= 0; i-- )); do
    file=${files[i]}
    name=${file##*/tori-}
    keep=$(( count++ < 7 ))
    if [[ ${name%%T*} != "$day" ]]; then
        day=${name%%T*}
        if (( days++ < 7 )); then keep=1; fi
    fi
    if (( !keep )) && [[ $file != "$backup" ]]; then rm -- "$file"; fi
done
printf '%s\n' "$backup"
