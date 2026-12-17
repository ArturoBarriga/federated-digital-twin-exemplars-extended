#!/bin/bash

# Tomato plot DTs Eclipse Ditto initialization

set -e

# Configuration
DITTO_URL="${DITTO_URL:-http://tomato-ditto-gateway:8080}"
COOPERATIVE_ID="${COOPERATIVE_ID:-tomato_cooperative}"
PLOT_COUNT="${PLOT_COUNT:-4}"
NAMESPACE="${NAMESPACE:-edt}"
POLICY_ID="${POLICY_ID:-$NAMESPACE:tomato_plots_policy}"
HEALTHY_LABEL="${HEALTHY_LABEL:-healthy}"
ASSESSMENT_INTERVAL_DAYS="${ASSESSMENT_INTERVAL_DAYS:-7}"

echo "[$COOPERATIVE_ID] Initializing $PLOT_COUNT Ditto things"

# Wait for Ditto Gateway to respond
for i in $(seq 1 60); do
    if curl -sf -H "x-ditto-pre-authenticated: nginx:ditto" "$DITTO_URL/api/2/things" > /dev/null 2>&1; then
        echo "[$COOPERATIVE_ID] Ditto is ready"
        break
    fi
    echo "[$COOPERATIVE_ID] Waiting for Ditto ($i/60)..."
    sleep 5
done

put_json() {
  local label="$1"
  local url="$2"
  local body="$3"
  local code=""
  for attempt in $(seq 1 12); do
    code=$(curl -s -o /dev/null -w "%{http_code}" -X PUT \
      -H "x-ditto-pre-authenticated: nginx:ditto" \
      -H "Content-Type: application/json" \
      "$url" -d "$body" || true)
    if [ "$code" = "201" ] || [ "$code" = "204" ]; then
      echo "[$COOPERATIVE_ID] $label created (HTTP $code)"
      return 0
    fi
    echo "[$COOPERATIVE_ID] $label returned HTTP $code, retrying ($attempt/12)..."
    sleep 5
  done
  echo "[$COOPERATIVE_ID] $label could not be created"
  return 0
}

# Step 1: Create Policy
POLICY_BODY=$(cat <<EOF
{
  "entries": {
    "DEFAULT": {
      "subjects": {
        "nginx:ditto": { "type": "nginx basic auth" }
      },
      "resources": {
        "thing:/":   { "grant": ["READ", "WRITE"], "revoke": [] },
        "policy:/":  { "grant": ["READ", "WRITE"], "revoke": [] },
        "message:/": { "grant": ["READ", "WRITE"], "revoke": [] }
      }
    }
  }
}
EOF
)

put_json "Policy $POLICY_ID" "$DITTO_URL/api/2/policies/$POLICY_ID" "$POLICY_BODY"

# Step 2: Create one Thing per plot with features
for i in $(seq 1 "$PLOT_COUNT"); do
  PLOT_ID="tomato_plot_$i"
  THING_ID="$NAMESPACE:$PLOT_ID"

  THING_BODY=$(cat <<EOF
{
  "policyId": "$POLICY_ID",
  "attributes": {
    "plot_id": "$PLOT_ID",
    "cooperative": "$COOPERATIVE_ID",
    "crop": "tomato",
    "description": "Digital Twin for $PLOT_ID"
  },
  "features": {
    "camera": {
      "properties": {
        "images": [],
        "image_format": "jpeg",
        "captured_at": ""
      }
    },
    "health": {
      "properties": {
        "status": "$HEALTHY_LABEL",
        "assessed_at": "",
        "assessment_interval_days": $ASSESSMENT_INTERVAL_DAYS
      }
    },
    "alert": {
      "properties": {
        "disease": "",
        "source": "",
        "issued_at": "",
        "acknowledged": true
      }
    }
  }
}
EOF
)

  put_json "Thing $THING_ID" "$DITTO_URL/api/2/things/$THING_ID" "$THING_BODY"
done

echo "[$COOPERATIVE_ID] Initialization complete"
