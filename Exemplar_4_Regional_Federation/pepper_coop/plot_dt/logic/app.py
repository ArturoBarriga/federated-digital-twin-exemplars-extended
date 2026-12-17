
#   Implementation of the pepper plot DT logic:
#   1. Periodically assesses the health of its plot with its preprocessor and SVM services
#   2. Writes the result to the healthStatus attribute of its NGSI-LD entity
#   3. Notifies its cooperative DT when a disease is detected
#   4. Reads the alerts of its cooperative DT and assesses its plot daily while an alert lasts
#   5. Exposes /assess, /state, /health
#

import os
import time
import threading
import logging
from datetime import datetime, timezone
import requests
from flask import Flask, jsonify

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
log = logging.getLogger("plot_logic")

PLOT_ID = os.environ.get("PLOT_ID", "pepper_plot_1")
ENTITY_ID = os.environ.get("ENTITY_ID", f"urn:ngsi-ld:AgriParcel:{PLOT_ID}")
DT_PORT = int(os.environ.get("DT_PORT", "5000"))
NGSILD_URL = os.environ.get("NGSILD_URL", "http://pepper-orion-ld:1026")
PREPROCESSOR_URL = os.environ.get("PREPROCESSOR_URL", "http://pepper-plot1-preprocessor:8000")
SVM_MODEL_URL = os.environ.get("SVM_MODEL_URL", "http://pepper-plot1-svm-model:8000")
ADAPTER_URL = os.environ.get("ADAPTER_URL", "http://pepper-adapter:8001")
HEALTHY = os.environ.get("HEALTHY_LABEL", "no_disease")

ASSESSMENT_INTERVAL_DAYS = float(os.environ.get("ASSESSMENT_INTERVAL_DAYS", "7"))
ALERT_ASSESSMENT_INTERVAL_DAYS = float(os.environ.get("ALERT_ASSESSMENT_INTERVAL_DAYS", "1"))
ALERT_DURATION_DAYS = float(os.environ.get("ALERT_DURATION_DAYS", "15"))
SECONDS_PER_DAY = float(os.environ.get("SECONDS_PER_DAY", "86400"))
ALERT_POLL_SECONDS = float(os.environ.get("ALERT_POLL_SECONDS", "30"))
INITIAL_ASSESSMENT_DELAY_SECONDS = float(os.environ.get("INITIAL_ASSESSMENT_DELAY_SECONDS", "120"))
RETRY_SECONDS = 30
SCHEDULER_TICK_SECONDS = min(5.0, max(0.5, SECONDS_PER_DAY / 120))

ENTITY_URL = f"{NGSILD_URL}/ngsi-ld/v1/entities/{ENTITY_ID}"
ATTRS_URL = f"{ENTITY_URL}/attrs/"
MEASUREMENTS = ["airTemperature", "relativeHumidity", "soilMoisture", "leafTemperature", "leafWetness"]

state = {                                   # current state of the plot DT
    "plot_id": PLOT_ID,
    "health_status": HEALTHY,
    "last_assessment": "",
    "assessment_interval_days": ASSESSMENT_INTERVAL_DAYS,
    "alert": None,                          # last alert received: {disease, source, issued_at}
}
decision_log = []                           # every assessment result
_last_assessment_ts = None
_next_assessment_ts = time.time() + INITIAL_ASSESSMENT_DELAY_SECONDS
_alert_until_ts = None
_state_lock = threading.Lock()
_assess_lock = threading.Lock()


def _iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if ts else ""


def _get_val(attr):
    if isinstance(attr, dict):
        return attr.get("value", "")
    return attr

def _prop(value):
    return {"type": "Property", "value": value}


# NGSI-LD data access
def read_entity():
    r = requests.get(ENTITY_URL, timeout=10)
    if r.status_code != 200:
        log.info(f"Entity not available (HTTP {r.status_code})")
        return None
    return r.json()


def write_attrs(attrs):
    r = requests.patch(ATTRS_URL, json=attrs, timeout=10)
    return r.status_code


# Send the detected disease to the adapter, which maps it onto the AAS of the cooperative DT
def notify_cooperative(status, assessed_at):
    notification = {
        "id": ENTITY_ID,
        "type": "AgriParcel",
        "healthStatus": _prop(status),
        "dateAssessed": _prop(assessed_at),
    }
    try:
        r = requests.post(f"{ADAPTER_URL}/notification", json=notification, timeout=120)
        log.info(f"Cooperative DT notified through the adapter (HTTP {r.status_code}): {r.text[:200]}")
        return r.status_code == 200
    except requests.RequestException as e:
        log.warning(f"Notification to the cooperative DT failed: {e}")
        return False


# Core assessment pipeline: 1) fetch measurements, 2) preprocess, 3) classify, 4) persist, and 5) notify
def run_assessment():
    global _last_assessment_ts, _next_assessment_ts
    t0 = time.time()
    log.info("Assessment STARTED")

    # 1. Fetch the latest measurements from the entity
    entity = read_entity()
    if entity is None or not _get_val(entity.get("dateObserved", "")):
        log.info("No measurements available yet")
        return None
    raw_payload = {name: _get_val(entity.get(name)) for name in MEASUREMENTS}
    log.info(f"Step 1/5: raw measurements: {raw_payload}")

    # 2. Send raw values to the preprocessor service (min-max normalisation)
    pp_resp = requests.post(f"{PREPROCESSOR_URL}/preprocess", json=raw_payload, timeout=10)
    if pp_resp.status_code != 200:
        log.info(f"Preprocessor returned {pp_resp.status_code}: {pp_resp.text[:200]}")
        return None
    model_input = pp_resp.json().get("modelInput")
    log.info(f"Step 2/5: normalised input: {model_input}")

    # 3. Send the preprocessed array to the SVM service for classification
    ml_resp = requests.post(f"{SVM_MODEL_URL}/predict", json={"modelInput": model_input}, timeout=10)
    if ml_resp.status_code != 200:
        log.info(f"SVM model returned {ml_resp.status_code}: {ml_resp.text[:200]}")
        return None
    status = ml_resp.json().get("output", "")
    if not status:
        return None
    log.info(f"Step 3/5: plot classified as \"{status}\"")

    # 4. Persist the result in the entity
    now = time.time()
    assessed_at = _iso(now)
    with _state_lock:
        state["health_status"] = status
        state["last_assessment"] = assessed_at
        _last_assessment_ts = now
        _next_assessment_ts = now + state["assessment_interval_days"] * SECONDS_PER_DAY
    code = write_attrs({"healthStatus": _prop(status), "dateAssessed": _prop(assessed_at)})
    log.info(f"Step 4/5: healthStatus updated (HTTP {code})")

    # 5. Notify the cooperative DT when a disease is detected
    notified = False
    if status != HEALTHY:
        log.warning(f"DISEASE DETECTED: {status}")
        notified = notify_cooperative(status, assessed_at)
    log.info(f"Step 5/5: cooperative DT notified={notified}")

    result = {
        "plot_id": PLOT_ID,
        "health_status": status,
        "measurements": raw_payload,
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


def write_assessment_interval():
    try:
        write_attrs({"assessmentIntervalDays": _prop(state["assessment_interval_days"])})
    except requests.RequestException as e:
        log.info(f"Assessment interval not written: {e}")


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
    write_assessment_interval()


# Read the alert attributes of the entity, where the adapter writes the alerts of the cooperative DT
def check_alert():
    entity = read_entity()
    if entity is None:
        return
    disease = _get_val(entity.get("alertDisease", ""))
    acknowledged = _get_val(entity.get("alertAcknowledged", True))
    if disease and not acknowledged:
        handle_alert(disease, _get_val(entity.get("alertSource", "")), _get_val(entity.get("alertIssuedAt", "")))
        write_attrs({"alertAcknowledged": _prop(True)})


def run_alert_loop():
    while True:
        try:
            check_alert()
        except requests.RequestException as e:
            log.debug(f"Alert check error: {e}")
        time.sleep(ALERT_POLL_SECONDS)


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
            write_assessment_interval()
        if now >= _next_assessment_ts:
            if assess() is None:
                _next_assessment_ts = time.time() + RETRY_SECONDS
        time.sleep(SCHEDULER_TICK_SECONDS)


# Flask routes
app = Flask(__name__)
app.json.sort_keys = False

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"plot_id": PLOT_ID, "status": "running"})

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
    threading.Thread(target=run_scheduler, daemon=True).start()
    threading.Thread(target=run_alert_loop, daemon=True).start()

    log.info("=" * 60)
    log.info(f"  {PLOT_ID} DT LOGIC STARTED")
    log.info(f"  NGSI-LD entity: {ENTITY_URL}")
    log.info(f"  Assessment interval: {ASSESSMENT_INTERVAL_DAYS} day(s), "
             f"{ALERT_ASSESSMENT_INTERVAL_DAYS} day(s) while alerted")
    log.info(f"  Alert duration: {ALERT_DURATION_DAYS} days (1 day = {SECONDS_PER_DAY}s)")
    log.info("=" * 60)
    app.run(host="0.0.0.0", port=DT_PORT, debug=False)
