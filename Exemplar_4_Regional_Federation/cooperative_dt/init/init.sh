#!/bin/bash

# Cooperative DT AAS Eclipse BaSyx initialization

set -e

# Configuration
AAS_URL="${AAS_URL:-http://tomato-coop-aas:8081}"
DT_ID="${COOPERATIVE_ID:-tomato_cooperative}"
CROP="${CROP:-tomato}"
PLOT_IDS="${PLOT_IDS:-tomato_plot_1,tomato_plot_2,tomato_plot_3,tomato_plot_4}"
HEALTHY_LABEL="${HEALTHY_LABEL:-healthy}"
SHELL_ID="${SHELL_ID:-https://edt.local/aas/$DT_ID}"
HEALTH_SM_ID="$SHELL_ID/submodels/health_status"
ALERTS_SM_ID="$SHELL_ID/submodels/outbreak_alerts"
DELEGATE_BASE="${DELEGATE_BASE:-http://tomato-coop-logic:5000/invoke}"

echo "[$DT_ID] Initializing BaSyx shell: $SHELL_ID"

# Wait for BaSyx AAS Environment to respond
for i in $(seq 1 60); do
    if curl -sf "$AAS_URL/shells" > /dev/null 2>&1; then break; fi
    echo "[$DT_ID] Waiting for BaSyx ($i/60)..."
    sleep 5
done

base64url() { echo -n "$1" | base64 -w0 | tr '+/' '-_' | tr -d '='; }

SHELL_ENC=$(base64url "$SHELL_ID")
HEALTH_SM_ENC=$(base64url "$HEALTH_SM_ID")
ALERTS_SM_ENC=$(base64url "$ALERTS_SM_ID")

# Step 1: Create AAS shell
echo "[$DT_ID] Creating shell..."
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$AAS_URL/shells" \
  -H "Content-Type: application/json" \
  -d "{
    \"idShort\": \"$DT_ID\",
    \"id\": \"$SHELL_ID\",
    \"assetInformation\": {
      \"assetKind\": \"Instance\",
      \"globalAssetId\": \"$SHELL_ID/asset\"
    }
  }")
if [ "$HTTP_CODE" = "409" ]; then
  echo "[$DT_ID] Shell already exists"
elif [ "$HTTP_CODE" != "201" ]; then
  echo "[$DT_ID] Shell creation returned $HTTP_CODE"
fi

# Step 2: Create submodels
create_or_update_submodel() {
  local label="$1"
  local encoded="$2"
  local body="$3"

  echo "[$DT_ID] Creating $label submodel..."
  HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$AAS_URL/submodels" \
    -H "Content-Type: application/json" -d "$body")
  if [ "$HTTP_CODE" = "409" ]; then
    echo "[$DT_ID] $label already exists, updating..."
    curl -s -X PUT "$AAS_URL/submodels/$encoded" \
      -H "Content-Type: application/json" -d "$body" > /dev/null
  elif [ "$HTTP_CODE" != "201" ]; then
    echo "[$DT_ID] $label creation returned $HTTP_CODE"
  fi
}

# Health status submodel
PLOT_COUNT=0
PLOT_ELEMENTS=""
IFS=',' read -ra PLOTS <<< "$PLOT_IDS"
for plot in "${PLOTS[@]}"; do
  PLOT_COUNT=$((PLOT_COUNT + 1))
  PLOT_ELEMENTS="$PLOT_ELEMENTS${PLOT_ELEMENTS:+,}
      { \"idShort\": \"$plot\", \"modelType\": \"Property\", \"valueType\": \"xs:string\", \"value\": \"$HEALTHY_LABEL\" }"
done

HEALTH_BODY=$(cat <<EOF
{
  "idShort": "HealthStatus",
  "id": "$HEALTH_SM_ID",
  "submodelElements": [
    { "idShort": "crop",            "modelType": "Property", "valueType": "xs:string", "value": "$CROP" },
    { "idShort": "plot_count",      "modelType": "Property", "valueType": "xs:int",    "value": "$PLOT_COUNT" },
    { "idShort": "affected_plots",  "modelType": "Property", "valueType": "xs:int",    "value": "0" },
    { "idShort": "alert_status",    "modelType": "Property", "valueType": "xs:string", "value": "normal" },
    { "idShort": "active_diseases", "modelType": "Property", "valueType": "xs:string", "value": "" },
    { "idShort": "last_update",     "modelType": "Property", "valueType": "xs:string", "value": "" },
    {
      "idShort": "plots",
      "modelType": "SubmodelElementCollection",
      "value": [$PLOT_ELEMENTS
      ]
    }
  ]
}
EOF
)

# Outbreak alerts submodel
ALERTS_BODY=$(cat <<EOF
{
  "idShort": "OutbreakAlerts",
  "id": "$ALERTS_SM_ID",
  "submodelElements": [
    { "idShort": "last_alert_sent",     "modelType": "Property", "valueType": "xs:string", "value": "" },
    { "idShort": "last_alert_received", "modelType": "Property", "valueType": "xs:string", "value": "" },
    {
      "idShort": "notify_outbreak",
      "modelType": "Operation",
      "qualifiers": [
        {
          "kind": "ConceptQualifier",
          "type": "invocationDelegation",
          "valueType": "xs:string",
          "value": "$DELEGATE_BASE/notify_outbreak"
        }
      ],
      "inputVariables": [
        { "value": { "idShort": "plot_id",     "valueType": "xs:string", "modelType": "Property" } },
        { "value": { "idShort": "disease",     "valueType": "xs:string", "modelType": "Property" } },
        { "value": { "idShort": "detected_at", "valueType": "xs:string", "modelType": "Property" } }
      ],
      "outputVariables": [
        { "value": { "idShort": "status",               "valueType": "xs:string", "modelType": "Property" } },
        { "value": { "idShort": "alerted_plots",        "valueType": "xs:int",    "modelType": "Property" } },
        { "value": { "idShort": "alerted_cooperatives", "valueType": "xs:string", "modelType": "Property" } }
      ]
    },
    {
      "idShort": "outbreak_alert",
      "modelType": "Operation",
      "qualifiers": [
        {
          "kind": "ConceptQualifier",
          "type": "invocationDelegation",
          "valueType": "xs:string",
          "value": "$DELEGATE_BASE/outbreak_alert"
        }
      ],
      "inputVariables": [
        { "value": { "idShort": "sender",      "valueType": "xs:string", "modelType": "Property" } },
        { "value": { "idShort": "credential",  "valueType": "xs:string", "modelType": "Property" } },
        { "value": { "idShort": "disease",     "valueType": "xs:string", "modelType": "Property" } },
        { "value": { "idShort": "detected_at", "valueType": "xs:string", "modelType": "Property" } }
      ],
      "outputVariables": [
        { "value": { "idShort": "status", "valueType": "xs:string", "modelType": "Property" } },
        { "value": { "idShort": "reason", "valueType": "xs:string", "modelType": "Property" } }
      ]
    }
  ]
}
EOF
)

create_or_update_submodel "HealthStatus"   "$HEALTH_SM_ENC" "$HEALTH_BODY"
create_or_update_submodel "OutbreakAlerts" "$ALERTS_SM_ENC" "$ALERTS_BODY"

# Step 3: Link submodels to shell
echo "[$DT_ID] Linking submodels to shell..."
existing_refs=$(curl -s "$AAS_URL/shells/$SHELL_ENC/submodel-refs")
link_ref() {
  local sm_id="$1"
  if ! echo "$existing_refs" | grep -q "\"value\":\"$sm_id\""; then
    curl -s -X POST "$AAS_URL/shells/$SHELL_ENC/submodel-refs" \
      -H "Content-Type: application/json" \
      -d "{
        \"type\": \"MODEL_REFERENCE\",
        \"keys\": [{ \"type\": \"Submodel\", \"value\": \"$sm_id\" }]
      }" > /dev/null
  fi
}
link_ref "$HEALTH_SM_ID"
link_ref "$ALERTS_SM_ID"

echo "[$DT_ID] Initialization complete"
