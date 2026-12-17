#!/bin/bash

# Pepper plot DTs NGSI-LD entity initialization

set -e

# Configuration
NGSILD_URL="${NGSILD_URL:-http://pepper-orion-ld:1026}"
COOPERATIVE_ID="${COOPERATIVE_ID:-pepper_cooperative}"
PLOT_COUNT="${PLOT_COUNT:-3}"
HEALTHY_LABEL="${HEALTHY_LABEL:-no_disease}"
ASSESSMENT_INTERVAL_DAYS="${ASSESSMENT_INTERVAL_DAYS:-7}"

echo "[$COOPERATIVE_ID] Initializing $PLOT_COUNT NGSI-LD entities"

# Wait for Orion-LD to respond
for i in $(seq 1 60); do
    if curl -sf "$NGSILD_URL/ngsi-ld/v1/entities/?type=AgriParcel" > /dev/null 2>&1; then
        echo "[$COOPERATIVE_ID] Orion-LD ready"
        break
    fi
    echo "[$COOPERATIVE_ID] Waiting for Orion-LD ($i/60)..."
    sleep 5
done

# Create one NGSI-LD entity per plot with initial property values
for i in $(seq 1 "$PLOT_COUNT"); do
  PLOT_ID="pepper_plot_$i"
  ENTITY_ID="urn:ngsi-ld:AgriParcel:$PLOT_ID"

  NGSILD_ENTITY=$(cat <<EOF
{
  "id": "$ENTITY_ID",
  "type": "AgriParcel",
  "plotId": { "type": "Property", "value": "$PLOT_ID" },
  "cooperative": { "type": "Property", "value": "$COOPERATIVE_ID" },
  "cropType": { "type": "Property", "value": "pepper" },
  "airTemperature": { "type": "Property", "value": 0 },
  "relativeHumidity": { "type": "Property", "value": 0 },
  "soilMoisture": { "type": "Property", "value": 0 },
  "leafTemperature": { "type": "Property", "value": 0 },
  "leafWetness": { "type": "Property", "value": 0 },
  "dateObserved": { "type": "Property", "value": "" },
  "healthStatus": { "type": "Property", "value": "$HEALTHY_LABEL" },
  "dateAssessed": { "type": "Property", "value": "" },
  "assessmentIntervalDays": { "type": "Property", "value": $ASSESSMENT_INTERVAL_DAYS },
  "alertDisease": { "type": "Property", "value": "" },
  "alertSource": { "type": "Property", "value": "" },
  "alertIssuedAt": { "type": "Property", "value": "" },
  "alertAcknowledged": { "type": "Property", "value": true }
}
EOF
)

  echo "[$COOPERATIVE_ID] Creating NGSI-LD entity $ENTITY_ID..."
  HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$NGSILD_URL/ngsi-ld/v1/entities/" \
    -H "Content-Type: application/json" -d "$NGSILD_ENTITY")
  if [ "$HTTP_CODE" = "409" ]; then
      echo "[$COOPERATIVE_ID] Entity already exists, resetting its health and alert attributes..."
      curl -s -X PATCH "$NGSILD_URL/ngsi-ld/v1/entities/$ENTITY_ID/attrs/" \
        -H "Content-Type: application/json" \
        -d '{
          "healthStatus": { "type": "Property", "value": "'"$HEALTHY_LABEL"'" },
          "assessmentIntervalDays": { "type": "Property", "value": '"$ASSESSMENT_INTERVAL_DAYS"' },
          "alertDisease": { "type": "Property", "value": "" },
          "alertAcknowledged": { "type": "Property", "value": true }
        }' > /dev/null
  elif [ "$HTTP_CODE" != "201" ]; then
      echo "[$COOPERATIVE_ID] Entity creation returned $HTTP_CODE"
  fi
done

echo "[$COOPERATIVE_ID] Initialization complete"
