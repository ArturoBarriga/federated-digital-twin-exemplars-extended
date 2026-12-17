
# Simulated camera of a tomato plot.
#
# Each tomato plot runs one instance. It:
#   1. Takes a capture of several leaf images every hour (stored synthetic images)
#   2. Pushes the capture to the camera feature of its plot DT (Eclipse Ditto thing)
#   3. Exposes /inject_disease and /clear_disease to enable testing
#

import os
import base64
import random
import time
import threading
from datetime import datetime, timezone
import requests
from flask import Flask, jsonify, request

SIMULATOR_PORT = int(os.environ.get("SIMULATOR_PORT", "5012"))
SYNC_INTERVAL_SECONDS = float(os.environ.get("SYNC_INTERVAL_SECONDS", "3600"))
IMAGES_PER_CAPTURE = int(os.environ.get("IMAGES_PER_CAPTURE", "4"))
PLOT_ID = os.environ.get("PLOT_ID", "tomato_plot_1")
THING_ID = os.environ.get("THING_ID", f"edt:{PLOT_ID}")
DITTO_URL = os.environ.get("DITTO_URL", "http://tomato-ditto-gateway:8080")
CAMERA_URL = f"{DITTO_URL}/api/2/things/{THING_ID}/features/camera"
DITTO_HEADERS = {"x-ditto-pre-authenticated": "nginx:ditto"}
HEALTHY = "healthy"
CLASSES = ["healthy", "spotted_wilt", "late_blight"]
IMAGES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images")

app = Flask(__name__)


def _ts():
    return datetime.now(timezone.utc).isoformat()


# Load the stored leaf images (JPEG) of every health status, base64-encoded
def load_leaf_images():
    images = {}
    for status in CLASSES:
        images[status] = []
        for name in sorted(os.listdir(IMAGES_DIR)):
            if name.startswith(status + "_"):
                with open(os.path.join(IMAGES_DIR, name), "rb") as f:
                    images[status].append(base64.b64encode(f.read()).decode())
    return images


LEAF_IMAGES = load_leaf_images()


# Simulates the camera of the plot. The plot is healthy until a disease is injected
class SimulatedCamera:
    def __init__(self):
        self._status = HEALTHY
        self._running = True
        self._lock = threading.Lock()

    # Wait until the thing of the plot has been created on the Ditto Gateway
    def wait_for_thing(self, retries=120, delay=5):
        for i in range(retries):
            try:
                r = requests.get(f"{DITTO_URL}/api/2/things/{THING_ID}", headers=DITTO_HEADERS, timeout=10)
                if r.status_code == 200:
                    print(f"[{PLOT_ID}Sim] Ditto thing ready", flush=True)
                    return
            except (requests.ConnectionError, requests.ReadTimeout):
                pass
            print(f"[{PLOT_ID}Sim] Waiting for the Ditto thing ({i+1}/{retries})...", flush=True)
            time.sleep(delay)
        print(f"[{PLOT_ID}Sim] Ditto thing not available, continuing anyway", flush=True)

    # Take one capture. In a diseased plot, most of the sampled leaves show symptoms
    def capture(self):
        if self._status == HEALTHY:
            symptomatic = 0
        else:
            symptomatic = random.randint(IMAGES_PER_CAPTURE - 1, IMAGES_PER_CAPTURE)
        leaves = [self._status] * symptomatic + [HEALTHY] * (IMAGES_PER_CAPTURE - symptomatic)
        random.shuffle(leaves)
        images = [random.choice(LEAF_IMAGES[leaf_status]) for leaf_status in leaves]
        return images, symptomatic

    # Take one capture and PUT it into the camera feature of the thing
    def push(self):
        with self._lock:
            images, symptomatic = self.capture()
            ts = _ts()
            feature = {
                "properties": {
                    "images": images,
                    "image_format": "jpeg",
                    "captured_at": ts,
                }
            }
            try:
                r = requests.put(CAMERA_URL, json=feature, headers=DITTO_HEADERS, timeout=10)
                print(
                    f"[{PLOT_ID}Sim][{ts}] Pushed capture to Ditto ({CAMERA_URL}): "
                    f"{len(images)} images, {symptomatic} with symptoms (HTTP {r.status_code})",
                    flush=True,
                )
            except Exception as e:
                print(f"[{PLOT_ID}Sim][{ts}] Push error: {e}", flush=True)

    # Continuous loop: push one capture every SYNC_INTERVAL_SECONDS
    def run_loop(self):
        self.wait_for_thing()
        print(f"[{PLOT_ID}Sim] Starting (interval={SYNC_INTERVAL_SECONDS}s, Ditto={DITTO_URL})", flush=True)
        while self._running:
            self.push()
            time.sleep(SYNC_INTERVAL_SECONDS)

    # Infect the plot with a disease and take a new capture straight away
    def inject_disease(self, disease):
        self._status = disease
        print(f"[{PLOT_ID}Sim] Disease injected: {disease}", flush=True)
        self.push()

    # Restore the healthy status and take a new capture straight away
    def clear_disease(self):
        self._status = HEALTHY
        print(f"[{PLOT_ID}Sim] Disease cleared, plot is healthy again", flush=True)
        self.push()

    def status(self):
        return self._status

    def stop(self):
        self._running = False


sim = SimulatedCamera()

# HTTP endpoints

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"plot_id": PLOT_ID, "status": "running", "plot_status": sim.status()})


@app.route("/inject_disease", methods=["POST"])
def inject_disease():
    data = request.get_json(force=True, silent=True)
    diseases = [c for c in CLASSES if c != HEALTHY]
    if data and data.get("disease") in diseases:
        sim.inject_disease(data["disease"])
        return jsonify({"status": "disease_injected", "plot_id": PLOT_ID, "disease": data["disease"]})
    return jsonify({"error": f"disease must be one of {diseases}"}), 400


@app.route("/clear_disease", methods=["POST"])
def clear_disease():
    sim.clear_disease()
    return jsonify({"status": "disease_cleared", "plot_id": PLOT_ID})


@app.route("/stop", methods=["POST"])
def stop_sim():
    sim.stop()
    return jsonify({"status": "stopped"})


if __name__ == "__main__":
    threading.Thread(target=sim.run_loop, daemon=True).start()
    print(f"[{PLOT_ID}Sim]   SIMULATOR STARTED", flush=True)
    print(f"[{PLOT_ID}Sim]   Plot: {PLOT_ID}", flush=True)
    print(f"[{PLOT_ID}Sim]   Target Ditto thing: {THING_ID}", flush=True)
    app.run(host="0.0.0.0", port=SIMULATOR_PORT, debug=False)
