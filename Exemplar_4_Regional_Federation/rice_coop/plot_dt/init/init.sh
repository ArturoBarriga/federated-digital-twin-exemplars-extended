#!/bin/bash

# Rice plot DTs AAS Eclipse BaSyx initialization

set -e

# Configuration
AAS_URL="${AAS_URL:-http://rice-plots-aas:8081}"
COOPERATIVE_ID="${COOPERATIVE_ID:-rice_cooperative}"
PLOT_COUNT="${PLOT_COUNT:-5}"
HEALTHY_LABEL="${HEALTHY_LABEL:-none}"
ASSESSMENT_INTERVAL_DAYS="${ASSESSMENT_INTERVAL_DAYS:-7}"
DELEGATE_URL_PATTERN="${DELEGATE_URL_PATTERN:-http://rice-plot%d-logic:5000/invoke}"

echo "[$COOPERATIVE_ID] Initializing $PLOT_COUNT BaSyx shells"

# Wait for BaSyx AAS Environment to respond
for i in $(seq 1 60); do
    if curl -sf "$AAS_URL/shells" > /dev/null 2>&1; then break; fi
    echo "[$COOPERATIVE_ID] Waiting for BaSyx ($i/60)..."
    sleep 5
done

base64url() { echo -n "$1" | base64 -w0 | tr '+/' '-_' | tr -d '='; }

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

for i in $(seq 1 "$PLOT_COUNT"); do
  DT_ID="rice_plot_$i"
  SHELL_ID="https://edt.local/aas/$DT_ID"
  MEASUREMENT_SM_ID="$SHELL_ID/submodels/plot_measurement"
  ASSESSMENT_SM_ID="$SHELL_ID/submodels/health_assessment"
  DELEGATE_BASE=$(printf "$DELEGATE_URL_PATTERN" "$i")

  SHELL_ENC=$(base64url "$SHELL_ID")
  MEASUREMENT_SM_ENC=$(base64url "$MEASUREMENT_SM_ID")
  ASSESSMENT_SM_ENC=$(base64url "$ASSESSMENT_SM_ID")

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
  # Measurement submodel
  MEASUREMENT_BODY=$(cat <<EOF
{
  "idShort": "PlotMeasurement",
  "id": "$MEASUREMENT_SM_ID",
  "submodelElements": [
    { "idShort": "air_temperature",   "modelType": "Property", "valueType": "xs:double", "value": "0" },
    { "idShort": "relative_humidity", "modelType": "Property", "valueType": "xs:double", "value": "0" },
    { "idShort": "leaf_wetness",      "modelType": "Property", "valueType": "xs:double", "value": "0" },
    { "idShort": "floodwater_level",  "modelType": "Property", "valueType": "xs:double", "value": "0" },
    { "idShort": "last_updated",      "modelType": "Property", "valueType": "xs:string", "value": "" }
  ]
}
EOF
)

  # Health assessment submodel
  ASSESSMENT_BODY=$(cat <<EOF
{
  "idShort": "HealthAssessment",
  "id": "$ASSESSMENT_SM_ID",
  "submodelElements": [
    { "idShort": "health_status",            "modelType": "Property", "valueType": "xs:string", "value": "$HEALTHY_LABEL" },
    { "idShort": "last_assessment_time",     "modelType": "Property", "valueType": "xs:string", "value": "" },
    { "idShort": "assessment_interval_days", "modelType": "Property", "valueType": "xs:double", "value": "$ASSESSMENT_INTERVAL_DAYS" },
    { "idShort": "alert_disease",            "modelType": "Property", "valueType": "xs:string", "value": "" },
    { "idShort": "alert_source",             "modelType": "Property", "valueType": "xs:string", "value": "" },
    { "idShort": "alert_time",               "modelType": "Property", "valueType": "xs:string", "value": "" },
    {
      "idShort": "assess",
      "modelType": "Operation",
      "qualifiers": [
        {
          "kind": "ConceptQualifier",
          "type": "invocationDelegation",
          "valueType": "xs:string",
          "value": "$DELEGATE_BASE/assess"
        }
      ],
      "outputVariables": [
        { "value": { "idShort": "health_status", "valueType": "xs:string", "modelType": "Property" } }
      ]
    },
    {
      "idShort": "alert",
      "modelType": "Operation",
      "qualifiers": [
        {
          "kind": "ConceptQualifier",
          "type": "invocationDelegation",
          "valueType": "xs:string",
          "value": "$DELEGATE_BASE/alert"
        }
      ],
      "inputVariables": [
        { "value": { "idShort": "disease",   "valueType": "xs:string", "modelType": "Property" } },
        { "value": { "idShort": "source",    "valueType": "xs:string", "modelType": "Property" } },
        { "value": { "idShort": "issued_at", "valueType": "xs:string", "modelType": "Property" } }
      ],
      "outputVariables": [
        { "value": { "idShort": "status", "valueType": "xs:string", "modelType": "Property" } }
      ]
    }
  ]
}
EOF
)

  create_or_update_submodel "PlotMeasurement"  "$MEASUREMENT_SM_ENC" "$MEASUREMENT_BODY"
  create_or_update_submodel "HealthAssessment" "$ASSESSMENT_SM_ENC"  "$ASSESSMENT_BODY"

  # Step 3: Link submodels to shell
  echo "[$DT_ID] Linking submodels to shell..."
  existing_refs=$(curl -s "$AAS_URL/shells/$SHELL_ENC/submodel-refs")
  link_ref "$MEASUREMENT_SM_ID"
  link_ref "$ASSESSMENT_SM_ID"
done

echo "[$COOPERATIVE_ID] Initialization complete"
