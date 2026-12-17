
#   Implementation of the cooperative DT logic:
#   1. Receives the outbreak notifications of its plot DTs and keeps their aggregated health status
#   2. Alerts all the plot DTs of its cooperative
#   3. Alerts the cooperative DTs of the crops that are susceptible to the detected disease
#   4. Accepts the alerts of the cooperatives listed in the agreement and translates the disease
#   5. Exposes /status, /health
#

import os
import json
import time
import base64
import hashlib
import threading
import logging
from datetime import datetime, timezone
import yaml
import requests
from flask import Flask, jsonify, request

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
log = logging.getLogger("cooperative_logic")

DT_PORT = int(os.environ.get("DT_PORT", "5000"))
AAS_URL = os.environ.get("AAS_URL", "http://tomato-coop-aas:8081")
PLOTS_AAS_URL = os.environ.get("PLOTS_AAS_URL", "http://tomato-adapter:8001")
PLOT_IDS = [p for p in os.environ.get("PLOT_IDS", "").split(",") if p]
CONFIG_PATH = os.environ.get("CONFIG_PATH", "/app/config.yaml")
AGREEMENT_PATH = os.environ.get("AGREEMENT_PATH", "/app/agreement.yaml")
ALERT_DURATION_DAYS = float(os.environ.get("ALERT_DURATION_DAYS", "15"))
SECONDS_PER_DAY = float(os.environ.get("SECONDS_PER_DAY", "86400"))

# Configuration maintained by the cooperative (vocabulary, susceptibility table, translations)
with open(CONFIG_PATH, "r") as f:
    config = yaml.safe_load(f)
# Alert-sharing agreement signed by the cooperatives (members, AAS interface, credentials)
with open(AGREEMENT_PATH, "r") as f:
    agreement = yaml.safe_load(f)

COOPERATIVE_ID = config["cooperative_id"]
CROP = config["crop"]
CREDENTIAL = str(config["credential"])
HEALTHY = config["vocabulary"]["healthy"]
DISEASES = config["vocabulary"]["diseases"]
SUSCEPTIBILITY = config.get("susceptibility") or {}
TRANSLATIONS = config.get("translations") or {}
MEMBERS = agreement["members"]
ALERT_OPERATION = agreement.get("operation", "outbreak_alert")

HEALTH_SM_ID = f"https://edt.local/aas/{COOPERATIVE_ID}/submodels/health_status"
ALERTS_SM_ID = f"https://edt.local/aas/{COOPERATIVE_ID}/submodels/outbreak_alerts"

plots = {                      # last status reported by each plot DT of the cooperative
    pid: {"status": HEALTHY, "last_report": "", "last_report_ts": 0.0} for pid in PLOT_IDS
}
sent_alerts = []               # alerts sent to other cooperative DTs
received_alerts = []           # alerts received from other cooperative DTs
_lock = threading.Lock()


def _iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()

def _encode_id(id_str):
    return base64.urlsafe_b64encode(id_str.encode()).decode().rstrip("=")

def _prop(id_short, value, value_type="xs:string"):
    return {"idShort": id_short, "modelType": "Property", "valueType": value_type, "value": value}

def _op_var(id_short, value, value_type="xs:string"):
    return {"value": _prop(id_short, value, value_type)}

def _read_args(body, names):
    args = body.get("inputArguments", []) if isinstance(body, dict) else body
    values = {}
    for i, arg in enumerate(args or []):
        prop = arg.get("value", {}) if isinstance(arg, dict) else {}
        if not isinstance(prop, dict):
            continue
        key = prop.get("idShort") or (names[i] if i < len(names) else None)
        if key:
            values[key] = prop.get("value")
    return values


# Invoke an AAS operation and return its output arguments (None if the invocation fails)
def invoke_operation(base_url, sm_id, operation, arguments, output_names):
    url = f"{base_url}/submodels/{_encode_id(sm_id)}/submodel-elements/{operation}/invoke"
    body = {"inputArguments": [_op_var(name, value) for name, value in arguments.items()]}
    try:
        r = requests.post(url, json=body, timeout=60)
        if r.status_code != 200:
            log.info(f"{operation} on {sm_id} returned {r.status_code}: {r.text[:200]}")
            return None
        return _read_args(r.json().get("outputArguments", []), output_names)
    except (requests.RequestException, ValueError) as e:
        log.info(f"{operation} on {sm_id} failed: {e}")
        return None


# Aggregated health status of the plots of the cooperative
def current_health():
    now = time.time()
    window = ALERT_DURATION_DAYS * SECONDS_PER_DAY
    with _lock:
        for plot in plots.values():
            if plot["status"] != HEALTHY and now - plot["last_report_ts"] > window:
                plot["status"] = HEALTHY
        statuses = {pid: plot["status"] for pid, plot in plots.items()}
        external = {a["translated_disease"] for a in received_alerts
                    if a["status"] == "accepted" and now - a["ts"] <= window}
    affected = [pid for pid, status in statuses.items() if status != HEALTHY]
    if affected:
        alert_status = "outbreak"
    elif external:
        alert_status = "alert"
    else:
        alert_status = "normal"
    return {
        "alert_status": alert_status,
        "affected_plots": affected,
        "active_diseases": sorted({statuses[pid] for pid in affected} | external),
        "plots": statuses,
        "last_update": _iso(now),
    }


# Write the aggregated health status to the HealthStatus submodel of the AAS
def publish_health_status():
    health = current_health()
    body = {
        "idShort": "HealthStatus",
        "id": HEALTH_SM_ID,
        "submodelElements": [
            _prop("crop", CROP),
            _prop("plot_count", str(len(PLOT_IDS)), "xs:int"),
            _prop("affected_plots", str(len(health["affected_plots"])), "xs:int"),
            _prop("alert_status", health["alert_status"]),
            _prop("active_diseases", ",".join(health["active_diseases"])),
            _prop("last_update", health["last_update"]),
            {
                "idShort": "plots",
                "modelType": "SubmodelElementCollection",
                "value": [_prop(pid, status) for pid, status in health["plots"].items()],
            },
        ],
    }
    try:
        r = requests.put(f"{AAS_URL}/submodels/{_encode_id(HEALTH_SM_ID)}", json=body, timeout=10)
        log.info(f"HealthStatus submodel updated: status={health['alert_status']}, "
                 f"affected_plots={len(health['affected_plots'])} (HTTP {r.status_code})")
    except requests.RequestException as e:
        log.info(f"HealthStatus update error: {e}")


def _patch_alert_property(name, value):
    try:
        url = f"{AAS_URL}/submodels/{_encode_id(ALERTS_SM_ID)}/submodel-elements/{name}/$value"
        requests.patch(url, json=value, timeout=5)
    except requests.RequestException:
        pass


# Alert every plot DT of the cooperative through the alert operation of its AAS
def alert_plots(disease, source, issued_at):
    alerted = []
    for plot_id in PLOT_IDS:
        sm_id = f"https://edt.local/aas/{plot_id}/submodels/health_assessment"
        arguments = {"disease": disease, "source": source, "issued_at": issued_at}
        if invoke_operation(PLOTS_AAS_URL, sm_id, "alert", arguments, ["status"]) is not None:
            alerted.append(plot_id)
    log.info(f"Plot DTs alerted of {disease} (source={source}): {alerted}")
    return alerted


# Alert the cooperative DTs whose crop is susceptible to the disease
def alert_cooperatives(disease, detected_at):
    susceptible_crops = SUSCEPTIBILITY.get(disease, [])
    log.info(f"Susceptibility table: {disease} affects {susceptible_crops}")
    alerted = []
    for member_id, member in MEMBERS.items():
        if member_id == COOPERATIVE_ID:
            continue
        if member["crop"] not in susceptible_crops:
            log.info(f"{member_id} not alerted: {member['crop']} is not susceptible to {disease}")
            continue
        arguments = {
            "sender": COOPERATIVE_ID,
            "credential": CREDENTIAL,
            "disease": disease,
            "detected_at": detected_at,
        }
        outputs = invoke_operation(member["aas_url"], member["submodel_id"], ALERT_OPERATION,
                                   arguments, ["status", "reason"])
        status = "failed" if outputs is None else outputs.get("status", "unknown")
        now = time.time()
        with _lock:
            sent_alerts.append({
                "to": member_id,
                "disease": disease,
                "status": status,
                "reason": (outputs or {}).get("reason", ""),
                "time": _iso(now),
            })
        if status == "accepted":
            alerted.append(member_id)
        log.info(f"Alert of {disease} sent to {member_id}: {status}")
    return alerted


# A plot DT of the cooperative has detected a disease
def handle_notification(plot_id, disease, detected_at):
    if plot_id not in plots:
        log.warning(f"Notification rejected: unknown plot {plot_id}")
        return {"status": "rejected", "alerted_plots": [], "alerted_cooperatives": []}
    if disease not in DISEASES:
        log.warning(f"Notification rejected: unknown disease {disease}")
        return {"status": "rejected", "alerted_plots": [], "alerted_cooperatives": []}

    now = time.time()
    issued_at = _iso(now)
    detected_at = detected_at or issued_at
    with _lock:
        plots[plot_id] = {"status": disease, "last_report": detected_at, "last_report_ts": now}
    log.warning(f"OUTBREAK NOTIFIED by {plot_id}: {disease}")

    alerted_plots = alert_plots(disease, COOPERATIVE_ID, issued_at)
    alerted_cooperatives = alert_cooperatives(disease, detected_at)
    publish_health_status()
    if alerted_cooperatives:
        _patch_alert_property("last_alert_sent", json.dumps(
            {"to": alerted_cooperatives, "disease": disease, "time": issued_at}))
    return {"status": "accepted", "alerted_plots": alerted_plots, "alerted_cooperatives": alerted_cooperatives}


# Another cooperative DT alerts of a disease detected in its plots
def handle_alert(sender, credential, disease, detected_at):
    now = time.time()
    issued_at = _iso(now)
    member = MEMBERS.get(sender)
    translated = None
    reason = ""
    # Only the cooperatives listed in the agreement are accepted, each with its own credential
    if member is None or sender == COOPERATIVE_ID:
        reason = "sender is not listed in the agreement"
    elif hashlib.sha256(str(credential).encode()).hexdigest() != member.get("credential_sha256"):
        reason = "invalid credential"
    else:
        translated = (TRANSLATIONS.get(sender) or {}).get(disease)
        if translated is None:
            reason = f"disease {disease} is not in the vocabulary mappings"

    record = {
        "from": sender,
        "disease": disease,
        "translated_disease": translated or "",
        "status": "rejected" if reason else "accepted",
        "reason": reason,
        "time": issued_at,
        "ts": now,
    }
    with _lock:
        received_alerts.append(record)
    if reason:
        log.warning(f"ALERT REJECTED from {sender}: {reason}")
        return {"status": "rejected", "reason": reason}

    log.warning(f"ALERT ACCEPTED from {sender}: {disease} (translated to {translated})")
    alert_plots(translated, sender, issued_at)
    publish_health_status()
    _patch_alert_property("last_alert_received", json.dumps(
        {"from": sender, "disease": translated, "time": issued_at}))
    return {"status": "accepted", "reason": ""}


# Flask routes
app = Flask(__name__)
app.json.sort_keys = False

# BaSyx operation delegation endpoint — notification of a plot DT of the cooperative
@app.route("/invoke/notify_outbreak", methods=["POST"])
def invoke_notify_outbreak():
    args = _read_args(request.get_json(silent=True) or {}, ["plot_id", "disease", "detected_at"])
    result = handle_notification(args.get("plot_id", ""), args.get("disease", ""), args.get("detected_at", ""))
    return jsonify([
        _op_var("status", result["status"]),
        _op_var("alerted_plots", str(len(result["alerted_plots"])), "xs:int"),
        _op_var("alerted_cooperatives", ",".join(result["alerted_cooperatives"])),
    ])


# BaSyx operation delegation endpoint — alert of another cooperative DT
@app.route("/invoke/outbreak_alert", methods=["POST"])
def invoke_outbreak_alert():
    args = _read_args(request.get_json(silent=True) or {}, ["sender", "credential", "disease", "detected_at"])
    result = handle_alert(args.get("sender", ""), args.get("credential", ""),
                          args.get("disease", ""), args.get("detected_at", ""))
    return jsonify([
        _op_var("status", result["status"]),
        _op_var("reason", result["reason"]),
    ])


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"cooperative_id": COOPERATIVE_ID, "status": "running", "plots": PLOT_IDS})


@app.route("/status", methods=["GET"])
def status():
    health = current_health()
    with _lock:
        return jsonify({
            "cooperative_id": COOPERATIVE_ID,
            "crop": CROP,
            "alert_status": health["alert_status"],
            "affected_plots": health["affected_plots"],
            "active_diseases": health["active_diseases"],
            "plots": health["plots"],
            "last_reports": {pid: plot["last_report"] for pid, plot in plots.items()},
            "alerts_sent": sent_alerts[-20:],
            "alerts_received": [{k: v for k, v in a.items() if k != "ts"} for a in received_alerts[-20:]],
        })


if __name__ == "__main__":
    log.info("=" * 60)
    log.info(f"  {COOPERATIVE_ID} DT LOGIC STARTED")
    log.info(f"  BaSyx URL: {AAS_URL}")
    log.info(f"  Plot DTs: {PLOT_IDS} (accessed as AASs at {PLOTS_AAS_URL})")
    log.info(f"  Diseases: {DISEASES}")
    log.info(f"  Susceptibility table: {SUSCEPTIBILITY}")
    log.info(f"  Agreement members: {list(MEMBERS.keys())}")
    log.info("=" * 60)
    app.run(host="0.0.0.0", port=DT_PORT, debug=False)
