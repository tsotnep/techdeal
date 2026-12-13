#!/usr/bin/env bash
# techdeal – deploy the latest version from GitHub.
#
# Usage (as user techdeal, inside the cloned repository folder):
#   ./deploy.sh            deploy the newest commit of main now (always rebuilds)
#   ./deploy.sh --auto     what the 5-minute timer runs: does nothing unless GitHub has a new commit
#
# Steps: check settings -> fetch from GitHub -> back up the database -> switch code -> rebuild ->
# check /health. If the site does not come back, it automatically returns to the previous version.
# .env, backups/ and logs/ are ignored by git, and the price database lives in the Docker volume
# techdeal_data, so none of them are ever touched.

# The whole script is one { ... } block, so bash reads it completely before running it:
# that way git can safely replace this file while it runs.
{
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

SITE="techdeal"; BRANCH="main"; PORT=8002; DB_SERVICE="worker"
AUTO=0; [[ "${1:-}" == "--auto" ]] && AUTO=1
mkdir -p backups logs
FAILED_FILE="logs/last-failed-commit"

stamp() { date '+%F %T'; }
say()   { printf '\n[%s] ==> %s\n' "$(stamp)" "$*"; }
fail()  { printf '\n[%s] ERROR: %s\n' "$(stamp)" "$*" >&2; exit 1; }

# Only one deploy at a time (the timer and a manual run must not overlap)
exec 9>"/tmp/${SITE}-deploy.lock"
if ! flock -n 9; then
  [[ $AUTO -eq 1 ]] && exit 0
  fail "Another deploy is running right now. Try again in a minute."
fi

# ---- 1. Sanity checks
command -v git    >/dev/null || fail "git is not installed: run  sudo apt -y install git"
command -v docker >/dev/null || fail "Docker is not installed."
[[ -d .git ]] || fail "$(pwd) is not a git repository."
[[ -f .env ]] || fail ".env is missing in $(pwd). Run:  cp .env.example .env && chmod 600 .env"

PROFILE=()   # keep the Cloudflare tunnel running if a tunnel token is set
if grep -Eq '^CLOUDFLARE_TUNNEL_TOKEN=.+' .env; then PROFILE=(--profile tunnel); fi

healthy() {
  for _ in $(seq 1 30); do
    curl -fsS "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1 && return 0
    sleep 2
  done
  return 1
}

# ---- 2. Fetch the code
git fetch --quiet origin "$BRANCH" || fail "Could not reach GitHub (check the deploy key)."
OLD="$(git rev-parse HEAD 2>/dev/null || echo none)"
NEW="$(git rev-parse "origin/$BRANCH")"

if [[ $AUTO -eq 1 ]]; then
  [[ "$OLD" == "$NEW" ]] && exit 0                                   # nothing new: stay silent
  if [[ -f "$FAILED_FILE" && "$(cat "$FAILED_FILE")" == "$NEW" ]]; then
    exit 0                                                           # this commit already failed once
  fi
  say "Automatic deploy: new version ${NEW:0:7} found"
else
  say "Deploying ${NEW:0:7} (currently ${OLD:0:7})"
fi
[[ "$OLD" != "$NEW" ]] && git --no-pager log --oneline "HEAD..origin/$BRANCH" 2>/dev/null | head -20 || true

# ---- 3. Back up the price database (if the worker is running)
BACKUP=""
if docker compose ps --status running --services 2>/dev/null | grep -qx "$DB_SERVICE"; then
  BACKUP="backups/${SITE}-$(date +%F-%H%M%S).sql.gz"
  say "Backing up the price database to $BACKUP"
  docker compose exec -T "$DB_SERVICE" python -m techdeal dump | gzip > "$BACKUP"
  [[ -s "$BACKUP" ]] || fail "Backup is empty – stopping, nothing was changed."
  ls -1t backups/"${SITE}"-*.sql.gz | tail -n +15 | xargs -r rm --   # keep the 14 newest
fi

# ---- 4. Switch to the new code (the server never edits code, so it simply matches GitHub)
git checkout --quiet -B "$BRANCH" "origin/$BRANCH"
git reset --quiet --hard "$NEW"
chmod +x deploy.sh scripts/*.sh 2>/dev/null || true

# ---- 5. Rebuild and restart
export GIT_COMMIT="${NEW:0:7}"
say "Building and restarting"
docker compose "${PROFILE[@]}" up -d --build --remove-orphans
docker image prune -f --filter label=site=techdeal >/dev/null 2>&1 || true

# ---- 6. Check the site; roll back automatically if it does not answer
if healthy; then
  rm -f "$FAILED_FILE"
  say "Done: version ${NEW:0:7} is live."
  [[ $AUTO -eq 0 ]] && { docker compose "${PROFILE[@]}" ps; docker compose logs --tail 8 worker || true; }
  # keep the log file small
  [[ -f logs/autodeploy.log ]] && tail -n 2000 logs/autodeploy.log > logs/.tmp && mv logs/.tmp logs/autodeploy.log
  exit 0
fi

say "Version ${NEW:0:7} did NOT come up. Last web messages:"
docker compose logs --tail 30 web || true
echo "$NEW" > "$FAILED_FILE"

if [[ "$OLD" != "none" && "$OLD" != "$NEW" ]]; then
  say "Rolling back to the previous version ${OLD:0:7}"
  git reset --quiet --hard "$OLD"
  export GIT_COMMIT="${OLD:0:7}"
  docker compose "${PROFILE[@]}" up -d --build --remove-orphans
  if healthy; then
    say "Rolled back: version ${OLD:0:7} is live again. ${NEW:0:7} will not be retried automatically."
  else
    say "Rollback did not come up either – check:  docker compose logs --tail 50 web"
  fi
fi
[[ -n "$BACKUP" ]] && echo "Database backup from before the update: $BACKUP"
exit 1
}
