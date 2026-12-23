#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"

if [[ $# != 1 ]]; then
    echo 'Usage: ./deploy.sh COMMIT' >&2
    exit 2
fi

TORI_DEPLOY_DIR=$(realpath -m -- "${TORI_DEPLOY_DIR:-.tori-deploy}")
TORI_ENV_FILE=$(realpath -e -- "${TORI_ENV_FILE:-.env.prod}")
export TORI_DEPLOY_DIR TORI_ENV_FILE
export COMPOSE_PROJECT_NAME=${COMPOSE_PROJECT_NAME:-tori-prod}
state=$TORI_DEPLOY_DIR
mkdir -p -- "$state/releases"
exec 9>"$state/deploy.lock"
flock -n 9 || { echo 'Another deployment or restore is running.' >&2; exit 1; }

current=
previous=
if [[ -f $state/active ]]; then
    { read -r current; read -r previous; } < "$state/active"
fi

compose() {
    local release=$1
    shift
    TORI_RELEASE=$release docker compose --env-file "$TORI_ENV_FILE" \
        -f "$state/releases/$release/compose.prod.yaml" "$@"
}

start() {
    compose "$1" up -d --no-deps --no-build --pull never --wait --wait-timeout 90 api web
}

# After the site and without waiting: a wrong provider key stops only its own worker.
start_workers() {
    compose "$1" up -d --no-deps --no-build --pull never --force-recreate mail-worker payment-worker ||
        echo 'Could not start the workers; check their logs.' >&2
}

# Keep only the active and the previous release.
prune() {
    local path image
    for path in "$state"/releases/*; do
        case ${path##*/} in "$target" | "$previous") ;; *) rm -rf -- "$path" ;; esac
    done
    docker image ls --format '{{.Repository}}:{{.Tag}}' \
        --filter "reference=$COMPOSE_PROJECT_NAME-api" --filter "reference=$COMPOSE_PROJECT_NAME-web" |
        while read -r image; do
            case ${image##*:} in "$target" | "$previous") ;; *) docker image rm "$image" ;; esac
        done
    docker image prune -f --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME"
}

staging=
staged_state=
switching=0
cleanup() {
    local status=$?
    if (( status != 0 && switching )); then
        if [[ -n $current ]]; then
            echo "Not switched; restarting $current." >&2
            start "$current" || echo 'Recovery failed; check service logs and database compatibility.' >&2
            start_workers "$current"
        else
            compose "$target" rm -sf api web || echo 'Could not remove failed application containers.' >&2
        fi
    fi
    if [[ -n $staging ]]; then rm -rf -- "$staging"; fi
    if [[ -n $staged_state ]]; then rm -f -- "$staged_state"; fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ $1 == --rollback ]]; then
    target=$previous
    if [[ -z $target ]]; then
        echo 'No previous release is recorded.' >&2
        exit 1
    fi
    docker image inspect "$COMPOSE_PROJECT_NAME-api:$target" "$COMPOSE_PROJECT_NAME-web:$target" >/dev/null
    # A release from before size exchanges would keep their stock held for ever and
    # give spent points back.
    exchanges=backend/migrations/versions/f_return_exchange.py
    if [[ -e $state/releases/$current/$exchanges && ! -e $state/releases/$target/$exchanges ]]; then
        # Stopped first: nobody can approve an exchange between this question and the switch.
        switching=1
        compose "$current" stop api mail-worker payment-worker
        found=$(compose "$current" exec -T postgres sh -ec \
            'PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -qAtX -v ON_ERROR_STOP=1' \
            <<<"SELECT EXISTS (SELECT FROM return_claims WHERE exchange_lot IS NOT NULL OR status = 'exchanged')")
        if [[ $found != f ]]; then
            echo "Not rolled back: $target cannot handle the size exchanges in the database. See DEPLOY.md, section 7." >&2
            exit 1
        fi
    fi
else
    target=$(git rev-parse --verify --end-of-options "$1^{commit}")
    if [[ ! -d $state/releases/$target ]]; then
        staging=$(mktemp -d -- "$state/releases/.build.XXXXXX")
        git archive "$target" | tar --same-permissions --no-same-owner -xf - -C "$staging"
        test -f "$staging/compose.prod.yaml"
        mv -T -- "$staging" "$state/releases/$target"
        staging=
    fi
    compose "$target" build api web
    if [[ $target != "$current" ]]; then
        compose "${current:-$target}" up -d --no-recreate --wait --wait-timeout 90 postgres
        ./backup.sh
        compose "$target" run --rm --no-deps --pull never -e 'PGOPTIONS=-c lock_timeout=5s' api alembic upgrade head
    fi
fi

# Deploying the active commit again only applies a changed environment file.
if [[ $target != "$current" ]]; then previous=$current; fi
staged_state=$(mktemp -- "$state/.active.XXXXXX")
printf '%s\n%s\n' "$target" "$previous" > "$staged_state"
switching=1
start "$target"
mv -fT -- "$staged_state" "$state/active"
switching=0
start_workers "$target"
prune >/dev/null || echo 'Could not remove every old release; check docker image ls.' >&2
echo "Active release: $target"
