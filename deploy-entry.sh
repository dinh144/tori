#!/usr/bin/env bash
# Run by the ToriDeploy command document (deploy-ssm-document.yaml) that .github/workflows/deploy.yml
# sends through AWS Systems Manager. Installed as /usr/local/bin/tori-deploy-entry (DEPLOY.md,
# section 7), outside /srv/tori, so a deployment cannot rewrite the check that lets it in.
# Accepts one commit id and nothing else.
set -euo pipefail
umask 077

sha=${1-}
if [[ $# != 1 || ! $sha =~ ^[0-9a-f]{40}$ ]]; then
    echo 'Expected one 40-character commit id.' >&2
    exit 2
fi

cd /srv/tori
git fetch -q https://github.com/dinh144/tori.git main
# Only the present tip of main: an old run started again must not bring back an older release.
if [[ $(git rev-parse FETCH_HEAD) != "$sha" ]]; then
    echo "$sha is not the tip of main any more; nothing deployed." >&2
    exit 1
fi
# The same refs ~/work/bin/tori-deploy pushes from the laptop, then the same command.
# main is checked out here; git refuses to move it unless it may update the files too.
git config receive.denyCurrentBranch updateInstead
git push -q . "$sha:refs/heads/main" "$sha:refs/remotes/origin/main"

# Output goes to a file first: a cancelled run must not stop a deployment half-way.
trap '' HUP
log=.tori-deploy/actions-deploy.log
status=0
./deploy.sh origin/main >"$log" 2>&1 || status=$?
# The output ends in a public log: leave out what Compose says about the environment file,
# because it can quote a piece of a secret.
unsafe='level=warning|variable is not set|failed to read .*env|unterminated quoted|missing a value|invalid (template|interpolation)|in variable name|key cannot contain'
# Systems Manager returns only the first 24,000 characters; the end of the log matters most.
{ LC_ALL=C grep -aEiv "$unsafe" -- "$log" || true; } | tail -c 20000
exit "$status"
