#!/usr/bin/env bash
set -euo pipefail
umask 077

if [[ $# != 2 || ! ( $2 == --live || $2 =~ ^[a-z_][a-z0-9_]{0,62}$ ) ]]; then
    echo 'Usage: ./restore.sh BACKUP_FILE NEW_DATABASE   rehearse into a new database' >&2
    echo '       ./restore.sh BACKUP_FILE --live         replace the live data and photos' >&2
    exit 2
fi
backup=$(realpath -- "$1")
cd -- "$(dirname -- "$0")"
export COMPOSE_PROJECT_NAME=${COMPOSE_PROJECT_NAME:-tori-prod}
state=${TORI_DEPLOY_DIR:-.tori-deploy}
mkdir -p -- "$state/backups"
exec 9>"$state/deploy.lock"
flock -n 9 || { echo 'Another deployment or restore is running.' >&2; exit 1; }
exec 8>"$state/backups/.lock"
flock 8

release=
file=compose.prod.yaml
if [[ $2 == --live ]]; then
    test -f "$state/active" || { echo 'Deploy a release first.' >&2; exit 1; }
    read -r release < "$state/active"
    file=$state/releases/$release/compose.prod.yaml
fi
compose() {
    local -x TORI_RELEASE=$release
    local command=(docker --log-level=error compose --env-file "${TORI_ENV_FILE:-.env.prod}" -f "$file")
    # Compose can quote a piece of a secret when it reads the file, so it does that unseen first.
    if ! "${command[@]}" config --quiet </dev/null >/dev/null 2>&1; then
        echo "Docker Compose cannot read ${TORI_ENV_FILE:-.env.prod}: look for an unmatched quote or an empty required value." >&2
        return 1
    fi
    "${command[@]}" "$@"
}
stamp=$(date -u +%Y%m%d%H%M%S)
database=$2
if [[ $2 == --live ]]; then database=restore_$stamp; fi

unpacked=$(mktemp -d -- "$state/.restore.XXXXXX")
created=
stopped=()
cleanup() {
    local status=$?
    if (( ${#stopped[@]} )); then
        compose start "${stopped[@]}" || echo 'Could not start the site again; check service logs.' >&2
    fi
    # Before any message: after a lost line, writing one fails and ends this function.
    rm -rf -- "$unpacked"
    if (( status != 0 )) && [[ -n $created ]]; then
        # A copy of every customer must not stay behind unnoticed.
        compose exec -T postgres sh -ec 'PGPASSWORD="$POSTGRES_PASSWORD" dropdb -h 127.0.0.1 -U "$POSTGRES_USER" --if-exists --force -- "$1"' \
            sh "$created" </dev/null || echo "Could not remove the unfinished copy $created." >&2
        echo 'Not restored; the live database was not changed.' >&2
    fi
    exit "$status"
}
trap cleanup EXIT
# Without these an interrupted restore ends with status 0 and keeps its copy.
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
tar -C "$unpacked" -xf "$backup" database.dump photos.tar

compose exec -T postgres sh -ec 'PGPASSWORD="$POSTGRES_PASSWORD" createdb -h 127.0.0.1 -U "$POSTGRES_USER" --template=template0 -- "$1"' \
    sh "$database" </dev/null
created=$database
compose exec -T postgres sh -ec '
    PGPASSWORD="$POSTGRES_PASSWORD" pg_restore -h 127.0.0.1 -U "$POSTGRES_USER" --single-transaction --exit-on-error --dbname="$1"
' sh "$database" < "$unpacked/database.dump"
if [[ $2 != --live ]]; then
    echo "Restored into $2; the live database and the photos were not changed."
    exit 0
fi

# The backup can be older than the running code.
compose run --rm --no-deps --pull never api sh -ec 'DATABASE_URL=${DATABASE_URL%/*}/$1 alembic upgrade head' sh "$database"
# The backup also brings back access that was ended after it. Ended again in the copy, so
# the site never runs with it. Guests keep their row, which their mailed order links need.
compose exec -T postgres sh -ec '
    PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$1" -qX \
        --single-transaction -v ON_ERROR_STOP=1
' sh "$database" <<'SQL'
DELETE FROM sessions;
DELETE FROM two_step_challenges;
DELETE FROM order_access_grants;
UPDATE guest_sessions SET token_hash = sha256(uuid_send(gen_random_uuid()));
UPDATE mail_proofs SET used_at = clock_timestamp()
WHERE used_at IS NULL AND purpose IN ('staff_invite', 'reset', 'access', 'claim');
SQL
compose run --rm -T photos --skip-old-files -xf - < "$unpacked/photos.tar"
mapfile -t stopped < <(compose ps --services --status running | grep -vx -e postgres -e web)
if (( ${#stopped[@]} )); then compose stop "${stopped[@]}"; fi
# One transaction: the site has the old database or the restored one, never neither.
compose exec -T postgres sh -ec '
    PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U "$POSTGRES_USER" -d postgres -qX \
        --single-transaction -v ON_ERROR_STOP=1 -v live="$POSTGRES_DB" -v old="$1" -v new="$2"
' sh "before_$database" "$database" <<'SQL'
ALTER DATABASE :"live" RENAME TO :"old";
ALTER DATABASE :"new" RENAME TO :"live";
SQL
created=
# The old database outlives the day too, so it must not name addresses either. The
# release that used it can be older than one of these tables.
compose exec -T postgres sh -ec '
    PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$1" -qX -v ON_ERROR_STOP=1
' sh "before_$database" <<'SQL' || { echo "Restored, but before_$database still holds network addresses. Remove it soon." >&2; exit 1; }
SELECT format('TRUNCATE %I', name)
FROM unnest(ARRAY['assistant_address_keys', 'assistant_daily_turns', 'login_limits']) AS name
WHERE to_regclass(name) IS NOT NULL \gexec
SQL
if (( ${#stopped[@]} )); then compose start "${stopped[@]}"; fi
stopped=()
if ! compose up -d --no-deps --no-build --pull never --no-recreate --wait --wait-timeout 90 api; then
    echo "The data was replaced, but the site does not answer; check docker logs. The replaced database is kept as before_$database." >&2
    exit 1
fi
echo "Restored. The replaced database is kept as before_$database."
