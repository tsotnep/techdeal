#!/usr/bin/env bash
# techdeal: one-time server setup. Run it as your usual admin user (the one that can use sudo):
#   bash setup-server.sh
# It is safe to run again: steps that are already done are skipped.
#
# What it does:
#   1. creates the Linux user "techdeal" and gives it Docker access (like the other sites)
#   2. makes a read-only GitHub deploy key and waits while you add it on GitHub
#   3. downloads the code into /home/techdeal/techdeal-site
#   4. creates .env with a new random key for the Chrome extension
#   5. starts the site (./deploy.sh) and turns on automatic updates every 5 minutes
set -euo pipefail

SITE="techdeal"
REPO="git@github.com:tsotnep/techdeal.git"
DIR="/home/${SITE}/${SITE}-site"
say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
as_site() { sudo -u "$SITE" -H bash -c "$1"; }

# ---- 1. user
if id "$SITE" >/dev/null 2>&1; then
  say "User $SITE already exists"
else
  say "Creating user $SITE"
  sudo adduser --disabled-password --gecos "" "$SITE"
fi
if getent group docker >/dev/null; then sudo usermod -aG docker "$SITE"; fi

# ---- 2. deploy key
as_site 'mkdir -p ~/.ssh && chmod 700 ~/.ssh
  [ -f ~/.ssh/github_techdeal ] || ssh-keygen -q -t ed25519 -f ~/.ssh/github_techdeal -N "" -C "techdeal-server"
  grep -q "github_techdeal" ~/.ssh/config 2>/dev/null || printf "Host github.com\n  IdentityFile ~/.ssh/github_techdeal\n  IdentitiesOnly yes\n" >> ~/.ssh/config
  chmod 600 ~/.ssh/config'

if as_site 'ssh -o StrictHostKeyChecking=accept-new -o BatchMode=yes -T git@github.com 2>&1 | grep -q "successfully authenticated"'; then
  say "GitHub already accepts this server's key"
else
  say "Add this key on GitHub"
  echo "Open https://github.com/tsotnep/techdeal/settings/keys -> Add deploy key"
  echo "Title: techdeal-server    Key: the line below    Leave 'Allow write access' unticked."
  echo
  as_site 'cat ~/.ssh/github_techdeal.pub'
  echo
  until as_site 'ssh -o StrictHostKeyChecking=accept-new -o BatchMode=yes -T git@github.com 2>&1 | grep -q "successfully authenticated"'; do
    read -r -p "Press Enter after you've added the key on GitHub... "
  done
  say "GitHub accepts the key"
fi

# ---- 3. code
if as_site "[ -d '$DIR/.git' ]"; then
  say "Code already downloaded in $DIR"
else
  say "Downloading the code into $DIR"
  as_site "git clone --quiet '$REPO' '$DIR'"
fi

# ---- 4. .env with a key for the Chrome extension
as_site "cd '$DIR'
  if [ ! -f .env ]; then cp .env.example .env; fi
  chmod 600 .env
  if ! grep -Eq '^INGEST_TOKEN=.+' .env; then
    sed -i \"s/^INGEST_TOKEN=.*/INGEST_TOKEN=\$(openssl rand -hex 24)/\" .env
  fi"

# ---- 5. start + automatic updates
say "Building and starting the site (the first time takes a few minutes)"
as_site "cd '$DIR' && ./deploy.sh"
as_site "cd '$DIR' && ./scripts/install-autodeploy.sh"

say "Done."
echo "Health check: $(curl -s http://127.0.0.1:8002/health || echo 'not answering yet')"
echo
echo "The key for the Chrome extension (copy it into the extension's settings; don't share it):"
as_site "grep '^INGEST_TOKEN=' '$DIR/.env' | cut -d= -f2-"
echo
echo "Next: make the site reachable through a Cloudflare tunnel (see the steps in the chat), then put"
echo "the tunnel token into the .env file:   sudo -u $SITE nano $DIR/.env   and run:"
echo "   sudo -iu $SITE bash -c 'cd $DIR && ./deploy.sh'"
