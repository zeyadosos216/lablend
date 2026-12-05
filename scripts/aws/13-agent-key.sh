#!/usr/bin/env bash
# Puts the Claude API key for the in-app assistant into the server's .env, without the key
# ever appearing on screen, in a command line, in shell history or in the repository.
#
#   1. Create a key at https://platform.claude.com -> Settings -> API keys, and click Copy.
#   2. Run:  bash scripts/aws/13-agent-key.sh
#      The key is read from the Windows clipboard (or from $ANTHROPIC_API_KEY if set),
#      sent over SSH on stdin, written to ~/lablend/.env (mode 600), and the clipboard is cleared.
#   3. The app container is recreated so it picks up the key.
#
#   bash scripts/aws/13-agent-key.sh --remove     switches the assistant off again
source "$(dirname "$0")/config.sh"
KEY="${SSH_KEY:-$HOME/.ssh/labsuser.pem}"

IP=$(awsq ec2 describe-instances --filters "Name=tag:Name,Values=$PROJECT-host" "Name=instance-state-name,Values=running" \
  --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)
[[ "$IP" == "None" || -z "$IP" ]] && { echo "No running $PROJECT-host instance. Run 03-ec2.sh first."; exit 1; }
SSH=(ssh -i "$KEY" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 "ec2-user@$IP")

KEYVAL=""
if [[ "${1:-}" != "--remove" ]]; then
  KEYVAL="${ANTHROPIC_API_KEY:-}"
  if [[ -z "$KEYVAL" ]] && command -v powershell.exe >/dev/null; then
    KEYVAL=$(powershell.exe -NoProfile -Command "Get-Clipboard" 2>/dev/null | tr -d '\r\n ')
  fi
  if [[ ! "$KEYVAL" =~ ^sk-ant-[A-Za-z0-9_-]{20,}$ ]]; then
    echo "No Claude API key found (expected it on the clipboard, starting with sk-ant-). Copy the key and run again."
    exit 1
  fi
fi

log "Writing ANTHROPIC_API_KEY to the server .env"
printf '%s\n' "$KEYVAL" | "${SSH[@]}" 'set -e; read -r k; f=~/lablend/.env; umask 077
  grep -v "^ANTHROPIC_API_KEY=" "$f" > "$f.tmp"; printf "ANTHROPIC_API_KEY=%s\n" "$k" >> "$f.tmp"; mv "$f.tmp" "$f"; chmod 600 "$f"'
unset KEYVAL
if command -v powershell.exe >/dev/null && [[ -z "${ANTHROPIC_API_KEY:-}" ]]; then
  powershell.exe -NoProfile -Command "Set-Clipboard -Value ' '" 2>/dev/null || true
  ok "clipboard cleared"
fi
"${SSH[@]}" '~/lablend/scripts/server/dc up -d app 2>&1 | tail -1' | sed 's/^/    /'
"${SSH[@]}" 'for i in $(seq 1 30); do [ "$(docker inspect -f "{{.State.Health.Status}}" lablend-app-1)" = healthy ] && break; sleep 2; done
  docker exec lablend-app-1 python -c "import os; print(\"    assistant key set:\", bool(os.environ.get(\"ANTHROPIC_API_KEY\")))"'
ok "done. Open the Assistant page on the site."
