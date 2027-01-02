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
    local -x TORI_RELEASE=$release
    local command=(docker --log-level=error compose --env-file "$TORI_ENV_FILE"
        -f "$state/releases/$release/compose.prod.yaml")
    # Compose can quote a piece of a secret when it reads the file, so it does that unseen first.
    if ! "${command[@]}" config --quiet </dev/null >/dev/null 2>&1; then
        echo "Docker Compose cannot read $TORI_ENV_FILE: look for an unmatched quote or an empty required value." >&2
        return 1
    fi
    "${command[@]}" "$@"
}

check_environment() {
    if ! compose "$1" config --quiet >/dev/null 2>&1; then
        echo "Nothing changed: Docker Compose cannot read $TORI_ENV_FILE. Look for an unmatched quote or an empty required value." >&2
        exit 1
    fi
    # Compose names what follows the $, which is a piece of the value.
    if TORI_RELEASE=$1 docker compose --env-file "$TORI_ENV_FILE" \
        -f "$state/releases/$1/compose.prod.yaml" config --quiet 2>&1 | grep 'variable is not set' >/dev/null; then
        echo "A value in $TORI_ENV_FILE is cut at a dollar sign. Put that value in single quotes." >&2
    fi
}

start() {
    compose "$1" up -d --no-deps --no-build --pull never --wait --wait-timeout 90 api web
}

# After the site and without waiting: a wrong provider key stops only its own worker.
start_workers() {
    compose "$1" up -d --no-deps --no-build --pull never --force-recreate mail-worker payment-worker ||
        echo 'Could not start the workers; check their logs.' >&2
    if compose "$1" config --services | grep -qx copilot; then
        compose "$1" up -d --no-deps --no-build --pull never copilot ||
            echo 'Could not start the chat runtime; the shop uses its own chat.' >&2
    fi
}

# Keep only the active and the previous release.
prune() {
    local path image
    for path in "$state"/releases/*; do
        case ${path##*/} in "$target" | "$previous") ;; *) rm -rf -- "$path" ;; esac
    done
    docker image ls --format '{{.Repository}}:{{.Tag}}' \
        --filter "reference=$COMPOSE_PROJECT_NAME-api" --filter "reference=$COMPOSE_PROJECT_NAME-web" \
        --filter "reference=$COMPOSE_PROJECT_NAME-copilot" |
        while read -r image; do
            case ${image##*:} in "$target" | "$previous") ;; *) docker image rm "$image" ;; esac
        done
    docker image prune -f --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME"
}

staging=
staged_state=
switching=0
cleanup() {
    local status=$? reminders=
    local containers=("$COMPOSE_PROJECT_NAME"-{api,payment-worker}-1)
    if (( status != 0 )) && [[ -n $current ]]; then
        echo "Not switched; restarting $current." >&2
        if (( switching )); then
            start "$current" || echo 'Recovery failed; check service logs and database compatibility.' >&2
        fi
        # The failed release may have renamed reminders that this worker does not know.
        if [[ ! -e $state/releases/$current/backend/migrations/versions/f_workshop_reminders.py ]]; then
            reminders=$(docker exec -i "$COMPOSE_PROJECT_NAME-postgres-1" sh -c \
                'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -qAtX' \
                <<<"SELECT EXISTS (SELECT FROM outbox_jobs WHERE kind = 'remind_workshop' AND status IN ('pending', 'leased'))") ||
                echo 'Could not check the workshop reminders.' >&2
        fi
        if [[ $reminders == t ]]; then
            echo "mail-worker is not started: $current cannot handle the pending workshop reminders in the database. See DEPLOY.md, section 7." >&2
        else
            containers+=("$COMPOSE_PROJECT_NAME-mail-worker-1")
        fi
        # Started, not created again: the old containers keep their own settings, so an
        # environment file prepared for the switch cannot send customer mail elsewhere.
        # Without Compose, which refuses every command while that file is malformed.
        docker start "${containers[@]}" >/dev/null ||
            echo 'Recovery failed; check service logs and database compatibility.' >&2
    elif (( status != 0 && switching )); then
        compose "$target" rm -sf api web || echo 'Could not remove failed application containers.' >&2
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
    # After a rollback the recorded release is the newer one. A restore can have put the
    # database back to before its migrations, and only a deployment runs those.
    for path in "$state/releases/$target"/backend/migrations/versions/*.py; do
        if [[ -e $path && ! -e $state/releases/$current/backend/migrations/versions/${path##*/} ]]; then
            echo "Not rolled back: $target is newer than the active release. Go forward with ./deploy.sh $target" >&2
            exit 1
        fi
    done
    check_environment "$target"
    docker image inspect "$COMPOSE_PROJECT_NAME-api:$target" "$COMPOSE_PROJECT_NAME-web:$target" >/dev/null
    # Data an older release would misread: the migration that brought it, its name and
    # the question. A release from before size exchanges would keep their stock held for
    # ever and give spent points back. One from before account security would stop all
    # mail on an unsent account notice, and its audit page fails on a deletion. One from
    # before after-sale services would delete trade-in photos after a day and keep the
    # credit tied to closed orders. One from before deposits would hand the goods over
    # without the rest of the price, and could not book a deposit that is still unpaid:
    # the customer would be charged without an order or a refund. One from before
    # warranty photos would delete them after a day, as photos never sent. One from
    # before point offers would take the points of an offer for those of the order and
    # take part of them back, and its audit page fails on an offer. One from before bank
    # transfers refuses the report of the money, never closes such an order and cannot
    # close its refund. One from before back-in-stock emails would stop all mail on an
    # unsent confirmation: requests nobody confirmed end here, because waiting for a
    # worker that cannot send would block the rollback. The older API also skips
    # two-step verification, and the older worker can close legacy workshop jobs and
    # never sends the new ones.
    # Keep the stock alert guard last, so that a refusal above it deletes nothing.
    guards=(
        f_return_exchange 'size exchanges' \
        "SELECT EXISTS (SELECT FROM return_claims WHERE exchange_lot IS NOT NULL OR status = 'exchanged')"
        f_account_deletion 'unsent account notices or confirmed deletions' \
        "SELECT EXISTS (SELECT FROM outbox_jobs JOIN mail_proofs ON payload->>'proof_id' = mail_proofs.id::text WHERE kind = 'send_mail_proof' AND status IN ('pending', 'leased') AND purpose IN ('password_changed', 'deletion_requested') AND used_at IS NULL AND expires_at > clock_timestamp()) OR EXISTS (SELECT FROM admin_audit_events WHERE action = 'account.delete')"
        f_after_sale 'trade-ins' \
        "SELECT EXISTS (SELECT FROM trade_ins)"
        f_deposit 'open deposit orders' \
        "SELECT EXISTS (SELECT FROM payments JOIN orders ON orders.id = order_id WHERE payments.state = 'deposit_paid' OR (method = 'card' AND expected_minor <> total_minor AND orders.state IN ('pending', 'checking')))"
        f_warranty_photos 'warranty photos' \
        "SELECT EXISTS (SELECT FROM return_photos WHERE warranty_id IS NOT NULL)"
        f_point_offers 'point offers' \
        "SELECT EXISTS (SELECT FROM point_offers)"
        f_bank_transfer 'open bank transfer orders, refunds or unknown transfers' \
        "SELECT EXISTS (SELECT FROM payments JOIN orders ON orders.id = payments.order_id WHERE method = 'bank_transfer' AND orders.state IN ('pending', 'checking')) OR EXISTS (SELECT FROM refunds WHERE settlement_key LIKE 'bank:%' AND status <> 'succeeded') OR EXISTS (SELECT FROM bank_transfers WHERE outcome = 'unmatched')"
        f_review_chat_photos 'photos of reviews and chats' \
        "SELECT EXISTS (SELECT FROM return_photos WHERE review_id IS NOT NULL OR thread_id IS NOT NULL)"
        f_two_step 'two-step sign-in factors' \
        "SELECT EXISTS (SELECT FROM two_step_factors WHERE last_accepted_step IS NOT NULL)"
        f_workshop_reminders 'pending workshop reminders' \
        "SELECT EXISTS (SELECT FROM outbox_jobs AS job LEFT JOIN bookings AS booking ON job.payload->>'booking_id' = booking.id::text WHERE job.status IN ('pending', 'leased') AND (job.kind = 'remind_workshop' OR (job.kind = 'remind_test_ride' AND booking.service_code <> 'test-ride')))"
        f_stock_alerts 'unsent back-in-stock confirmations' \
        "WITH ended AS (DELETE FROM mail_proofs WHERE purpose = 'stock_alert' AND used_at IS NULL) SELECT false"
    )
    stopped=0
    for (( i = 0; i < ${#guards[@]}; i += 3 )); do
        marker=backend/migrations/versions/${guards[i]}.py
        if [[ ! -e $state/releases/$current/$marker || -e $state/releases/$target/$marker ]]; then continue; fi
        if (( !stopped )); then
            # Stopped first: nothing new is written between this question and the switch.
            stopped=1
            compose "$current" stop api mail-worker payment-worker
        fi
        found=$(compose "$current" exec -T postgres sh -ec \
            'PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -qAtX -v ON_ERROR_STOP=1' \
            <<<"${guards[i + 2]}")
        if [[ $found != f ]]; then
            echo "Not rolled back: $target cannot handle the ${guards[i + 1]} in the database. See DEPLOY.md, section 7." >&2
            exit 1
        fi
    done
else
    target=$(git rev-parse --verify --end-of-options "$1^{commit}")
    if [[ ! -d $state/releases/$target ]]; then
        staging=$(mktemp -d -- "$state/releases/.build.XXXXXX")
        git archive "$target" | tar --same-permissions --no-same-owner -xf - -C "$staging"
        test -f "$staging/compose.prod.yaml"
        mv -T -- "$staging" "$state/releases/$target"
        staging=
    fi
    check_environment "$target"
    # Compose takes a quoted blank for a value, the mail worker does not.
    if compose "$target" config mail-worker | grep -E "^ +TORI_SMTP_[A-Z]+: (' +'|\" +\")$" >/dev/null; then
        echo 'Not deployed: a TORI_SMTP_ value is only spaces. Fill it in or leave it empty.' >&2
        exit 1
    fi
    compose "$target" build api web
    compose "$target" build copilot || echo 'Could not build the chat runtime; the shop uses its own chat.' >&2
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
