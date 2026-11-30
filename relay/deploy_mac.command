#!/bin/bash
cd "$(dirname "$0")"
echo "=== Seamstress party-sync relay: deploy to your own Cloudflare account ==="
if ! command -v node >/dev/null 2>&1; then
  echo "Node.js is required: install it from https://nodejs.org (LTS), then run this again."
  read -n 1 -s -r -p "Press any key to close"; exit 1
fi
echo "A browser window will open: sign in to Cloudflare (a free account is enough) and allow Wrangler."
npx --yes wrangler@3 login && npx --yes wrangler@3 deploy || { echo "Deploy failed, see above."; read -n 1 -s -r; exit 1; }
echo
echo "Done. Copy the https://seamstress-relay.....workers.dev address above into"
echo "Seamstress > Settings > Party sync > Relay address. Your party members paste the same address."
read -n 1 -s -r -p "Press any key to close"
