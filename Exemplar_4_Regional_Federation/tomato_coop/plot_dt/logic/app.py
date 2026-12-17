
#   Implementation of the tomato plot DT logic:
#   1. Periodically assesses the health of its plot with its preprocessor and CNN services
#   2. Writes the result to the health feature of its Ditto thing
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

PLOT_ID = os.environ.get("PLOT_ID", "tomato_plot_1")
THING_ID = os.environ.get("THING_ID", f"edt:{PLOT_ID}")
DT_PORT = int(os.environ.get("DT_PORT", "5000"))
DITTO_URL = os.environ.get("DITTO_URL", "http://tomato-ditto-gateway:8080")
PREPROCESSOR_URL = os.environ.get("PREPROCESSOR_URL", "http://tomato-plot1-preprocessor:8000")
CNN_MODEL_URL = os.environ.get("CNN_MODEL_URL", "http://tomato-plot1-cnn-model:8000")
ADAPTER_URL = os.environ.get("ADAPTER_URL", "http://tomato-adapter:8001")
HEALTHY = os.environ.get("HEALTHY_LABEL", "healthy")
MIN_SYMPTOMATIC_IMAGES = int(os.environ.get("MIN_SYMPTOMATIC_IMAGES", "2"))

ASSESSMENT_INTERVAL_DAYS = float(os.environ.get("ASSESSMENT_INTERVAL_DAYS", "7"))
ALERT_ASSESSMENT_INTERVAL_DAYS = float(os.environ.get("ALERT_ASSESSMENT_INTERVAL_DAYS", "1"))
ALERT_DURATION_DAYS = float(os.environ.get("ALERT_DURATION_DAYS", "15"))
SECONDS_PER_DAY = float(os.environ.get("SECONDS_PER_DAY", "86400"))
ALERT_POLL_SECONDS = float(os.environ.get("ALERT_POLL_SECONDS", "30"))
INITIAL_ASSESSMENT_DELAY_SECONDS = float(os.environ.get("INITIAL_ASSESSMENT_DELAY_SECONDS", "120"))
RETRY_SECONDS = 30
SCHEDULER_TICK_SECONDS = min(5.0, max(0.5, SECONDS_PER_DAY / 120))

THING_URL = f"{DITTO_URL}/api/2/things/{THING_ID}"
DITTO_HEADERS = {"x-ditto-pre-authenticated": "nginx:ditto"}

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


# Ditto data access
def read_latest_images():
    r = requests.get(f"{THING_URL}/features/camera/properties", headers=DITTO_HEADERS, timeout=10)
    if r.status_code != 200:
        log.info(f"Camera feature not available (HTTP {r.status_code})")
        return [], ""
    props = r.json()
    return props.get("images", []), props.get("captured_at", "")


def write_health(status, assessed_at, images_assessed, symptomatic_images):
    feature = {
        "properties": {
            "status": status,
            "assessed_at": assessed_at,
            "assessment_interval_days": state["assessment_interval_days"],
            "images_assessed": images_assessed,
            "symptomatic_images": symptomatic_images,
        }
    }
    r = requests.put(f"{THING_URL}/features/health", json=feature, headers=DITTO_HEADERS, timeout=10)
    log.info(f"Health feature updated: status={status} (HTTP {r.status_code})")


def write_assessment_interval():
    try:
        requests.put(
            f"{THING_URL}/features/health/properties/assessment_interval_days",
            json=state["assessment_interval_days"], headers=DITTO_HEADERS, timeout=10,
        )
    except requests.RequestException as e:
        log.info(f"Assessment interval not written: {e}")


# Send the detected disease to the adapter, which maps it onto the AAS of the cooperative DT
def notify_cooperative(status, assessed_at):
    notification = {
        "thingId": THING_ID,
        "features": {"health": {"properties": {"status": status, "assessed_at": assessed_at}}},
    }
    try:
        r = requests.post(f"{ADAPTER_URL}/notification", json=notification, timeout=120)
        log.info(f"Cooperative DT notified through the adapter (HTTP {r.status_code}): {r.text[:200]}")
        return r.status_code == 200
    except requests.RequestException as e:
        log.warning(f"Notification to the cooperative DT failed: {e}")
        return False


# Core assessment pipeline: 1) fetch images, 2) preprocess, 3) classify, 4) persist, and 5) notify
def run_assessment():
    global _last_assessment_ts, _next_assessment_ts
    t0 = time.time()
    log.info("Assessment STARTED")

    # 1. Fetch the latest leaf images from the thing
    images, captured_at = read_latest_images()
    if not images:
        log.info("No leaf images available yet")
        return None
    log.info(f"Step 1/5: {len(images)} leaf images captured at {captured_at}")

    # 2. Send the images to the preprocessor service (decoding, resizing, normalisation)
    pp_resp = requests.post(f"{PREPROCESSOR_URL}/preprocess", json={"images": images}, timeout=30)
    if pp_resp.status_code != 200:
        log.info(f"Preprocessor returned {pp_resp.status_code}: {pp_resp.text[:200]}")
        return None
    model_input = pp_resp.json().get("modelInput")
    log.info(f"Step 2/5: preprocessor returned {len(model_input)} tensors")

    # 3. Send the tensors to the CNN service for classification
    ml_resp = requests.post(f"{CNN_MODEL_URL}/predict", json={"modelInput": model_input}, timeout=30)
    if ml_resp.status_code != 200:
        log.info(f"CNN model returned {ml_resp.status_code}: {ml_resp.text[:200]}")
        return None
    labels = [p["label"] for p in ml_resp.json().get("output", [])]
    log.info(f"Step 3/5: CNN labels per image: {labels}")

    counts = {}
    for label in labels:
        if label != HEALTHY:
            counts[label] = counts.get(label, 0) + 1
    status = HEALTHY
    if counts:
        disease = max(counts, key=counts.get)
        if counts[disease] >= MIN_SYMPTOMATIC_IMAGES:
            status = disease
    symptomatic = counts.get(status, 0)

    # 4. Persist the result in the health feature of the thing
    now = time.time()
    assessed_at = _iso(now)
    with _state_lock:
        state["health_status"] = status
        state["last_assessment"] = assessed_at
        _last_assessment_ts = now
        _next_assessment_ts = now + state["assessment_interval_days"] * SECONDS_PER_DAY
    write_health(status, assessed_at, len(labels), symptomatic)
    log.info(f"Step 4/5: plot classified as \"{status}\" ({symptomatic}/{len(labels)} images with symptoms)")

    # 5. Notify the cooperative DT when a disease is detected
    notified = False
    if status != HEALTHY:
        log.warning(f"DISEASE DETECTED: {status}")
        notified = notify_cooperative(status, assessed_at)
    log.info(f"Step 5/5: cooperative DT notified={notified}")

    result = {
        "plot_id": PLOT_ID,
        "health_status": status,
        "images_assessed": len(labels),
        "symptomatic_images": symptomatic,
        "image_labels": labels,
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
    write_assessment_interval()


# Read the alert feature of the thing, where the adapter writes the alerts of the cooperative DT
def check_alert():
    r = requests.get(f"{THING_URL}/features/alert/properties", headers=DITTO_HEADERS, timeout=10)
    if r.status_code != 200:
        return
    props = r.json()
    if props.get("disease") and not props.get("acknowledged", True):
        handle_alert(props["disease"], props.get("source", ""), props.get("issued_at", ""))
        requests.put(
            f"{THING_URL}/features/alert/properties/acknowledged",
            json=True, headers=DITTO_HEADERS, timeout=10,
        )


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
    log.info(f"  Ditto thing: {THING_URL}")
    log.info(f"  Assessment interval: {ASSESSMENT_INTERVAL_DAYS} day(s), "
             f"{ALERT_ASSESSMENT_INTERVAL_DAYS} day(s) while alerted")
    log.info(f"  Alert duration: {ALERT_DURATION_DAYS} days (1 day = {SECONDS_PER_DAY}s)")
    log.info("=" * 60)
    app.run(host="0.0.0.0", port=DT_PORT, debug=False)
