#!/usr/bin/env bash
# Puts the model API key for the in-app assistant into the server's .env, without the key
# ever appearing on screen, in a command line, in shell history or in the repository.
# The provider is recognised from the key itself:
#
#   sk-ant-...  Claude (Anthropic API)          https://platform.claude.com -> Settings -> API keys
#   AIza... or AQ....  Gemini API (free tier)         https://aistudio.google.com/apikey
#   gsk_...     Groq (free tier)                https://console.groq.com/keys
#   (Gemini and Groq are used through their OpenAI-compatible endpoints: AGENT_PROVIDER=openai)
#
#   1. Create a key and click Copy.
#   2. Run:  bash scripts/aws/13-agent-key.sh          (optional: AGENT_MODEL=<name> to pick the model)
#      The key is read from the Windows clipboard (or from $AGENT_KEY if set), sent over SSH on
#      stdin, written to ~/lablend/.env (mode 600), and the clipboard is cleared.
#      For Gemini/Groq without AGENT_MODEL, the server lists the provider's models and a
#      tool-capable default is chosen.
#   3. The app container is recreated so it picks up the key.
#
#   bash scripts/aws/13-agent-key.sh --remove     switches the assistant off again
source "$(dirname "$0")/config.sh"
KEY="${SSH_KEY:-$HOME/.ssh/labsuser.pem}"

IP=$(awsq ec2 describe-instances --filters "Name=tag:Name,Values=$PROJECT-host" "Name=instance-state-name,Values=running" \
  --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)
[[ "$IP" == "None" || -z "$IP" ]] && { echo "No running $PROJECT-host instance. Run 03-ec2.sh first."; exit 1; }
SSH=(ssh -i "$KEY" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 "ec2-user@$IP")

KEYVAL=""; PROVIDER=""; BASE_URL=""; MODEL="${AGENT_MODEL:-}"; PICK=""
if [[ "${1:-}" != "--remove" ]]; then
  KEYVAL="${AGENT_KEY:-${ANTHROPIC_API_KEY:-}}"
  if [[ -z "$KEYVAL" ]] && command -v powershell.exe >/dev/null; then
    KEYVAL=$(powershell.exe -NoProfile -Command "Get-Clipboard" 2>/dev/null | tr -d '\r\n ')
  fi
  if [[ "$KEYVAL" =~ ^sk-ant-[A-Za-z0-9_-]{20,}$ ]]; then
    PROVIDER=anthropic; MODEL="${MODEL:-claude-opus-5-5}"
  elif [[ "$KEYVAL" =~ ^AIza[A-Za-z0-9_-]{30,}$ || "$KEYVAL" =~ ^AQ\.[A-Za-z0-9_.-]{30,}$ ]]; then   # old and new Google key formats
    PROVIDER=openai; BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai"
    MODEL="${MODEL:-gemini-3.5-flash-lite}"   # free tier; tool calls in < 1 s on 2026-12-19 (3.5-flash timed out, 3.8-flash overloaded, 2.5 closed to new users)
  elif [[ "$KEYVAL" =~ ^gsk_[A-Za-z0-9]{20,}$ ]]; then
    PROVIDER=openai; BASE_URL="https://api.groq.com/openai/v1"; PICK="gpt-oss-120b|llama-3.3-70b"
  else
    echo "No API key found on the clipboard (expected one starting with sk-ant-, AIza, AQ. or gsk_). Copy the key and run again."
    exit 1
  fi
fi

log "Writing the assistant settings to the server .env (provider: ${PROVIDER:-none})"
# One stream to "bash -s" on the server: line 1 reads line 2 (the key) into $k, then the script follows.
# bash reads a piped script byte by byte, so "read" gets exactly the key line.
{ echo 'read -r k'; printf '%s\n' "$KEYVAL"; cat <<'REMOTE'
set -e; f=~/lablend/.env; umask 077
if [ -n "$PICK" ] && [ -z "$MODEL" ]; then    # ask the provider which models exist; prefer a tool-capable one
  MODEL=$(printf 'header = "Authorization: Bearer %s"\n' "$k" | curl -fsS --max-time 15 -K - "$BASE_URL/models" | python3 -c '
import json, re, sys
ids = [m["id"].split("/", 1)[1] if m["id"].startswith("models/") else m["id"] for m in json.load(sys.stdin)["data"]]
ok = [i for i in ids if re.search(sys.argv[1], i) and not re.search("image|tts|audio|live|embed|vision|guard|preview|exp", i)]
print(sorted(ok)[-1] if ok else "")' "$PICK")
  [ -n "$MODEL" ] || { echo "    could not choose a model; run again with AGENT_MODEL=<name>"; exit 1; }
fi
grep -vE '^(ANTHROPIC_API_KEY|AGENT_PROVIDER|AGENT_BASE_URL|AGENT_API_KEY|AGENT_MODEL)=' "$f" > "$f.tmp" || true
case "$PROVIDER" in
  anthropic) printf 'AGENT_PROVIDER=anthropic\nANTHROPIC_API_KEY=%s\nAGENT_MODEL=%s\n' "$k" "$MODEL" >> "$f.tmp" ;;
  openai)    printf 'AGENT_PROVIDER=openai\nAGENT_BASE_URL=%s\nAGENT_API_KEY=%s\nAGENT_MODEL=%s\n' "$BASE_URL" "$k" "$MODEL" >> "$f.tmp" ;;
esac
mv "$f.tmp" "$f"; chmod 600 "$f"
echo "    model: ${MODEL:-none (assistant switched off)}"
REMOTE
} | "${SSH[@]}" "PROVIDER='$PROVIDER' BASE_URL='$BASE_URL' MODEL='$MODEL' PICK='$PICK' bash -s"
unset KEYVAL
if command -v powershell.exe >/dev/null && [[ -z "${AGENT_KEY:-}${ANTHROPIC_API_KEY:-}" ]]; then
  powershell.exe -NoProfile -Command "Set-Clipboard -Value ' '" 2>/dev/null || true
  ok "clipboard cleared"
fi
"${SSH[@]}" '~/lablend/scripts/server/dc up -d app 2>&1 | tail -1' | sed 's/^/    /'
"${SSH[@]}" 'for i in $(seq 1 30); do [ "$(docker inspect -f "{{.State.Health.Status}}" lablend-app-1)" = healthy ] && break; sleep 2; done
  docker exec lablend-app-1 python -c "from lablend import agent; print(\"    assistant configured:\", agent.configured(), \"| provider:\", agent.PROVIDER, \"| model:\", agent.MODEL)"'
ok "done. Open the Assistant page on the site."
