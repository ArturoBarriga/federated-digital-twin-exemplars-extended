
#   Implementation of the rice plot DT logic:
#   1. Periodically reads its own measurements from its AAS and forwards them to its CEP engine
#   2. Periodically assesses the health of its plot with the rules matched by its CEP engine
#   3. Writes the result to the HealthAssessment submodel of its AAS
#   4. Notifies its cooperative DT when a disease is detected
#   5. Receives the alerts of its cooperative DT and assesses its plot daily while an alert lasts
#   6. Exposes /assess, /state, /health
#

import os
import time
import base64
import threading
import logging
from datetime import datetime, timezone
import requests
from flask import Flask, jsonify, request

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
log = logging.getLogger("plot_logic")

PLOT_ID = os.environ.get("PLOT_ID", "rice_plot_1")
DT_PORT = int(os.environ.get("DT_PORT", "5000"))
AAS_URL = os.environ.get("AAS_URL", "http://rice-plots-aas:8081")
CEP_ENGINE_URL = os.environ.get("CEP_ENGINE_URL", "http://rice-plot1-cep-engine:8000")
COOPERATIVE_ID = os.environ.get("COOPERATIVE_ID", "rice_cooperative")
COOP_AAS_URL = os.environ.get("COOP_AAS_URL", "http://rice-coop-aas:8081")
HEALTHY = os.environ.get("HEALTHY_LABEL", "none")

ASSESSMENT_INTERVAL_DAYS = float(os.environ.get("ASSESSMENT_INTERVAL_DAYS", "7"))
ALERT_ASSESSMENT_INTERVAL_DAYS = float(os.environ.get("ALERT_ASSESSMENT_INTERVAL_DAYS", "1"))
ALERT_DURATION_DAYS = float(os.environ.get("ALERT_DURATION_DAYS", "15"))
SECONDS_PER_DAY = float(os.environ.get("SECONDS_PER_DAY", "86400"))
INITIAL_ASSESSMENT_DELAY_SECONDS = float(os.environ.get("INITIAL_ASSESSMENT_DELAY_SECONDS", "120"))
RETRY_SECONDS = 30
SCHEDULER_TICK_SECONDS = min(5.0, max(0.5, SECONDS_PER_DAY / 120))

SYNC_INTERVAL_SECONDS = float(os.environ.get("SYNC_INTERVAL_SECONDS", "900"))
MEASUREMENT_POLL_SECONDS = max(1.0, SYNC_INTERVAL_SECONDS / 3)


def _encode_id(id_str):
    return base64.urlsafe_b64encode(id_str.encode()).decode().rstrip("=")

MEASUREMENT_SM_ID = f"https://edt.local/aas/{PLOT_ID}/submodels/plot_measurement"
ASSESSMENT_SM_ID = f"https://edt.local/aas/{PLOT_ID}/submodels/health_assessment"
COOP_SM_ID = f"https://edt.local/aas/{COOPERATIVE_ID}/submodels/outbreak_alerts"
MEASUREMENT_URL = f"{AAS_URL}/submodels/{_encode_id(MEASUREMENT_SM_ID)}"
ASSESSMENT_URL = f"{AAS_URL}/submodels/{_encode_id(ASSESSMENT_SM_ID)}"
NOTIFY_URL = f"{COOP_AAS_URL}/submodels/{_encode_id(COOP_SM_ID)}/submodel-elements/notify_outbreak/invoke"
MEASUREMENTS = ["air_temperature", "relative_humidity", "leaf_wetness", "floodwater_level"]

state = {                                   # current state of the plot DT
    "plot_id": PLOT_ID,
    "health_status": HEALTHY,
    "last_assessment": "",
    "assessment_interval_days": ASSESSMENT_INTERVAL_DAYS,
    "alert": None,                          # last alert received: {disease, source, issued_at}
    "readings_forwarded": 0,                # readings sent to the CEP engine
}
decision_log = []                           # every assessment result
_started_at = datetime.now(timezone.utc).isoformat()
_last_assessment_ts = None
_next_assessment_ts = time.time() + INITIAL_ASSESSMENT_DELAY_SECONDS
_alert_until_ts = None
_state_lock = threading.Lock()
_assess_lock = threading.Lock()


def _iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if ts else ""

def _op_var(id_short, value, value_type="xs:string"):
    return {"value": {"idShort": id_short, "modelType": "Property", "valueType": value_type, "value": value}}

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


# BaSyx data access
def _patch_property(name, value):
    try:
        url = f"{ASSESSMENT_URL}/submodel-elements/{name}/$value"
        r = requests.patch(url, json=str(value), timeout=5)
        if not r.ok:
            log.info(f"PATCH {name} failed: {r.status_code} {r.text[:100]}")
    except requests.RequestException as e:
        log.info(f"PATCH {name} error: {e}")


def fetch_own_readings():
    r = requests.get(MEASUREMENT_URL, timeout=5)
    if not r.ok:
        return None
    reading = {}
    for e in r.json().get("submodelElements", []):
        reading[e.get("idShort")] = e.get("value")
    return reading


# Forward every new reading of the AAS, as an event, to the CEP engine
def run_measurement_loop():
    last_seen = ""
    while True:
        try:
            reading = fetch_own_readings()
            if reading and reading.get("last_updated") and reading["last_updated"] != last_seen:
                event = {name: float(reading[name]) for name in MEASUREMENTS}
                event["plot_id"] = PLOT_ID
                event["observed_at"] = reading["last_updated"]
                r = requests.post(f"{CEP_ENGINE_URL}/events", json=event, timeout=5)
                if r.ok:
                    last_seen = reading["last_updated"]
                    state["readings_forwarded"] += 1
                    log.info(f"Reading forwarded to the CEP engine: {event}")
        except (requests.RequestException, ValueError, KeyError, TypeError) as e:
            log.debug(f"Measurement loop error: {e}")
        time.sleep(MEASUREMENT_POLL_SECONDS if last_seen else min(MEASUREMENT_POLL_SECONDS, 10.0))


# Invoke the notify_outbreak operation of the AAS of the cooperative DT
def notify_cooperative(status, assessed_at):
    body = {
        "inputArguments": [
            _op_var("plot_id", PLOT_ID),
            _op_var("disease", status),
            _op_var("detected_at", assessed_at),
        ]
    }
    try:
        r = requests.post(NOTIFY_URL, json=body, timeout=120)
        log.info(f"Cooperative DT notified (HTTP {r.status_code}): {r.text[:200]}")
        return r.status_code == 200
    except requests.RequestException as e:
        log.warning(f"Notification to the cooperative DT failed: {e}")
        return False


# Core assessment pipeline: 1) ask the CEP engine, 2) classify, 3) persist, and 4) notify
def run_assessment():
    global _last_assessment_ts, _next_assessment_ts
    t0 = time.time()
    log.info("Assessment STARTED")

    # 1. Ask the CEP engine which expert rules have matched since the last assessment
    since = state["last_assessment"] or _started_at
    r = requests.get(f"{CEP_ENGINE_URL}/detections", params={"since": since}, timeout=10)
    if r.status_code != 200:
        log.info(f"CEP engine returned {r.status_code}: {r.text[:200]}")
        return None
    detections = r.json().get("detections", [])
    log.info(f"Step 1/4: rules matched since {since}: {detections}")

    # 2. The plot is affected by the disease whose rule has matched most often
    status = HEALTHY
    if detections:
        status = max(detections, key=lambda d: d.get("matches", 0)).get("disease", HEALTHY)
    log.info(f"Step 2/4: plot classified as \"{status}\"")

    # 3. Persist the result in the HealthAssessment submodel of the AAS
    now = time.time()
    assessed_at = _iso(now)
    with _state_lock:
        state["health_status"] = status
        state["last_assessment"] = assessed_at
        _last_assessment_ts = now
        _next_assessment_ts = now + state["assessment_interval_days"] * SECONDS_PER_DAY
    _patch_property("health_status", status)
    _patch_property("last_assessment_time", assessed_at)
    log.info("Step 3/4: HealthAssessment submodel updated")

    # 4. Notify the cooperative DT when a disease is detected
    notified = False
    if status != HEALTHY:
        log.warning(f"DISEASE DETECTED: {status}")
        notified = notify_cooperative(status, assessed_at)
    log.info(f"Step 4/4: cooperative DT notified={notified}")

    result = {
        "plot_id": PLOT_ID,
        "health_status": status,
        "rules_matched": detections,
        "notified_cooperative": notified,
        "timestamp": assessed_at,
    }
    decision_log.append(result)
    log.info(f"Assessment COMPLETE (status={status}, took {time.time() - t0:.2f}s)")
    return result


def assess():
    if not _assess_lock.acquire(blocking=False):
        log.info("Assessment already running")
        return None
    try:
        return run_assessment()
    except requests.RequestException as e:
        log.info(f"Assessment error: {e}")
        return None
    finally:
        _assess_lock.release()


# Increase the assessment frequency to once a day while the alert lasts
def handle_alert(disease, source, issued_at):
    global _alert_until_ts, _next_assessment_ts
    now = time.time()
    with _state_lock:
        state["alert"] = {"disease": disease, "source": source, "issued_at": issued_at}
        state["assessment_interval_days"] = ALERT_ASSESSMENT_INTERVAL_DAYS
        _alert_until_ts = now + ALERT_DURATION_DAYS * SECONDS_PER_DAY
        last = _last_assessment_ts if _last_assessment_ts else now
        _next_assessment_ts = min(_next_assessment_ts, last + ALERT_ASSESSMENT_INTERVAL_DAYS * SECONDS_PER_DAY)
    log.warning(f"ALERT RECEIVED: disease={disease}, source={source}. "
                f"Assessing every {ALERT_ASSESSMENT_INTERVAL_DAYS} day(s) "
                f"until {ALERT_DURATION_DAYS} days pass without new cases")
    _patch_property("alert_disease", disease)
    _patch_property("alert_source", source)
    _patch_property("alert_time", issued_at)
    _patch_property("assessment_interval_days", ALERT_ASSESSMENT_INTERVAL_DAYS)


# Run the assessments on schedule and return to the weekly frequency when the alert expires
def run_scheduler():
    global _alert_until_ts, _next_assessment_ts
    while True:
        now = time.time()
        if _alert_until_ts and now >= _alert_until_ts:
            with _state_lock:
                _alert_until_ts = None
                state["assessment_interval_days"] = ASSESSMENT_INTERVAL_DAYS
                last = _last_assessment_ts if _last_assessment_ts else now
                _next_assessment_ts = last + ASSESSMENT_INTERVAL_DAYS * SECONDS_PER_DAY
            log.info(f"{ALERT_DURATION_DAYS} days without new cases: "
                     f"assessing every {ASSESSMENT_INTERVAL_DAYS} day(s) again")
            _patch_property("assessment_interval_days", ASSESSMENT_INTERVAL_DAYS)
        if now >= _next_assessment_ts:
            if assess() is None:
                _next_assessment_ts = time.time() + RETRY_SECONDS
        time.sleep(SCHEDULER_TICK_SECONDS)


# Flask routes
app = Flask(__name__)
app.json.sort_keys = False

# BaSyx operation delegation endpoint — called by the AAS server of the rice plots
@app.route("/invoke/assess", methods=["POST"])
def invoke_assess():
    result = assess()
    status = result["health_status"] if result else state["health_status"]
    return jsonify([_op_var("health_status", status)])


# BaSyx operation delegation endpoint — alert of the cooperative DT
@app.route("/invoke/alert", methods=["POST"])
def invoke_alert():
    body = request.get_json(silent=True) or {}
    args = _read_args(body, ["disease", "source", "issued_at"])
    if not args.get("disease"):
        return jsonify([_op_var("status", "rejected")])
    handle_alert(args["disease"], args.get("source", ""), args.get("issued_at", ""))
    return jsonify([_op_var("status", "alerted")])


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"plot_id": PLOT_ID, "status": "running"})

# Convenience REST endpoint to trigger an assessment (bypasses BaSyx delegation)
@app.route("/assess", methods=["POST"])
def assess_route():
    result = assess()
    if result is None:
        return jsonify({"error": "Assessment failed"}), 503
    return jsonify(result)

@app.route("/state", methods=["GET"])
def get_state():
    with _state_lock:
        current = dict(state)
    current["alert_active"] = _alert_until_ts is not None
    current["alert_until"] = _iso(_alert_until_ts)
    current["next_assessment"] = _iso(_next_assessment_ts)
    return jsonify(current)

@app.route("/logs", methods=["GET"])
def get_logs():
    return jsonify({"decision_log": decision_log[-50:]})


if __name__ == "__main__":
    threading.Thread(target=run_measurement_loop, daemon=True).start()
    threading.Thread(target=run_scheduler, daemon=True).start()

    log.info("=" * 60)
    log.info(f"  {PLOT_ID} DT LOGIC STARTED")
    log.info(f"  BaSyx URL: {AAS_URL}")
    log.info(f"  CEP engine: {CEP_ENGINE_URL}")
    log.info(f"  Assessment interval: {ASSESSMENT_INTERVAL_DAYS} day(s), "
             f"{ALERT_ASSESSMENT_INTERVAL_DAYS} day(s) while alerted")
    log.info(f"  Alert duration: {ALERT_DURATION_DAYS} days (1 day = {SECONDS_PER_DAY}s)")
    log.info("=" * 60)
    app.run(host="0.0.0.0", port=DT_PORT, debug=False)
