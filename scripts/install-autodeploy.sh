#!/usr/bin/env bash
# Turns on automatic deploys: every 5 minutes the server checks GitHub and runs ./deploy.sh --auto.
# Run once, as the site's user, from anywhere:   ./scripts/install-autodeploy.sh
# Turn it off again:                             ./scripts/install-autodeploy.sh --remove
set -euo pipefail
DIR="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
MARK="# autodeploy:${DIR}"
LINE="*/5 * * * * ${DIR}/deploy.sh --auto >> ${DIR}/logs/autodeploy.log 2>&1 ${MARK}"

mkdir -p "$DIR/logs"
CURRENT="$(crontab -l 2>/dev/null | grep -vF "$MARK" || true)"
if [[ "${1:-}" == "--remove" ]]; then
  printf '%s\n' "$CURRENT" | sed '/^$/d' | crontab -
  echo "Automatic deploys are OFF for $DIR"
  exit 0
fi
printf '%s\n%s\n' "$CURRENT" "$LINE" | sed '/^$/d' | crontab -
echo "Automatic deploys are ON for $DIR (every 5 minutes, branch main)."
echo "Log file: $DIR/logs/autodeploy.log"
crontab -l | grep -F "$MARK"
