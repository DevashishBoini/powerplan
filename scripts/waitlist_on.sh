#!/usr/bin/env bash
# Flip Flagsmith `waitlist_mode` ON (or OFF with `off`). Invoked by the NudgeBee runbook.
# Needs an Admin API token (NOT the SDK env key). Verify the endpoint against
# https://docs.flagsmith.com/clients/rest (Admin API: update feature state).
#
#   FLAGSMITH_ADMIN_KEY   Admin API token (Organisation settings -> API keys)
#   FLAGSMITH_ENV_ID      environment API key / id used in the Admin API path
#   FLAGSMITH_FEATURE_ID  numeric feature id of waitlist_mode
set -euo pipefail
ENABLED=true; [ "${1:-on}" = "off" ] && ENABLED=false
: "${FLAGSMITH_ADMIN_KEY:?}" "${FLAGSMITH_ENV_ID:?}" "${FLAGSMITH_FEATURE_ID:?}"
API="${FLAGSMITH_API:-https://api.flagsmith.com/api/v1}"
AUTH=(-H "Authorization: Api-Key ${FLAGSMITH_ADMIN_KEY}" -H "Content-Type: application/json")

# find the feature state id for this environment + feature
STATE_ID=$(curl -fsS "${AUTH[@]}" \
  "${API}/environments/${FLAGSMITH_ENV_ID}/featurestates/?feature=${FLAGSMITH_FEATURE_ID}" \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["results"][0]["id"])')

curl -fsS -X PATCH "${AUTH[@]}" -d "{\"enabled\": ${ENABLED}}" \
  "${API}/environments/${FLAGSMITH_ENV_ID}/featurestates/${STATE_ID}/" >/dev/null
echo "waitlist_mode enabled=${ENABLED}"
