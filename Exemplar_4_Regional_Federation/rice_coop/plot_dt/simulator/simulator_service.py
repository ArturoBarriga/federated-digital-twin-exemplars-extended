
# Simulated sensors of a rice plot.
#
# Each rice plot runs one instance. It:
#   1. Generates the readings of four sensors every 15 minutes: air temperature,
#      relative humidity, leaf wetness, and floodwater level
#   2. Pushes the readings to its plot DT (AAS on Eclipse BaSyx)
#   3. Exposes /inject_disease and /clear_disease to enable testing
#

import os
import math
import random
import base64
import time
import threading
from datetime import datetime, timedelta, timezone
import requests
from flask import Flask, jsonify, request

SIMULATOR_PORT = int(os.environ.get('SIMULATOR_PORT', '5012'))
SYNC_INTERVAL_SECONDS = float(os.environ.get('SYNC_INTERVAL_SECONDS', '900'))
PLOT_ID = os.environ.get('PLOT_ID', 'rice_plot_1')
AAS_URL = os.environ.get('AAS_URL', 'http://rice-plots-aas:8081')
SM_ID = f"https://edt.local/aas/{PLOT_ID}/submodels/plot_measurement"
SM_ENC = base64.urlsafe_b64encode(SM_ID.encode()).decode().rstrip("=")
SUBMODEL_URL = f"{AAS_URL}/submodels/{SM_ENC}"
STATUSES = ["none", "PYRIOR", "COCHMI"]
HEALTHY = "none"
SAMPLE_PERIOD_MINUTES = 15

app = Flask(__name__)


def _ts():
    return datetime.now(timezone.utc).isoformat()


# Simulates air temperature, relative humidity, leaf wetness, and floodwater level sensors
class SimulatedRicePlot:

    def __init__(self):
        self._status = HEALTHY
        self._time = datetime.now(timezone.utc)
        self._air_offset = random.uniform(-1.0, 1.0)
        self._floodwater = random.uniform(6.0, 9.0)
        self._running = True
        self._lock = threading.Lock()

    # Advance the simulated clock by one sample period and return the new reading
    def step(self):
        self._time += timedelta(minutes=SAMPLE_PERIOD_MINUTES)
        hour = self._time.hour + self._time.minute / 60.0
        diurnal = math.sin((hour - 9.0) / 24.0 * 2 * math.pi)

        if self._status == "PYRIOR":
            # Persistent drizzle and fog: the leaves never dry
            air_temperature = 24.0 + 2.0 * diurnal + random.uniform(-0.5, 0.5)
            relative_humidity = random.uniform(92.0, 99.0)
            leaf_wetness = random.uniform(88.0, 100.0)
            self._floodwater = max(5.0, min(10.0, self._floodwater + random.uniform(-0.2, 0.2)))
        elif self._status == "COCHMI":
            # Warm and humid weather on a drained plot
            air_temperature = 31.0 + 2.0 * diurnal + random.uniform(-0.5, 0.5)
            relative_humidity = random.uniform(86.0, 95.0)
            leaf_wetness = random.uniform(65.0, 100.0)
            self._floodwater = random.uniform(0.0, 0.8)
        else:
            # Normal conditions: diurnal temperature cycle, drier air during the day
            air_temperature = 24.0 + self._air_offset + 6.0 * diurnal + random.uniform(-0.8, 0.8)
            relative_humidity = 68.0 - 2.5 * (air_temperature - 24.0) + random.uniform(-5.0, 5.0)
            relative_humidity = max(40.0, min(88.0, relative_humidity))
            # Dew wets the leaves for five hours at the end of the night
            if 2.0 <= hour < 7.0:
                leaf_wetness = random.uniform(86.0, 100.0)
            else:
                leaf_wetness = random.uniform(0.0, 25.0)
            self._floodwater = max(5.0, min(10.0, self._floodwater + random.uniform(-0.2, 0.2)))

        return {
            "air_temperature": round(air_temperature, 1),
            "relative_humidity": round(relative_humidity, 1),
            "leaf_wetness": round(leaf_wetness, 1),
            "floodwater_level": round(self._floodwater, 1),
        }

    def _build_submodel(self, reading, ts):
        elements = []
        for name, value in reading.items():
            elements.append({
                "idShort": name,
                "modelType": "Property",
                "valueType": "xs:double",
                "value": str(value),
            })
        elements.append({
            "idShort": "last_updated",
            "modelType": "Property",
            "valueType": "xs:string",
            "value": ts,
        })
        return {"idShort": "PlotMeasurement", "id": SM_ID, "submodelElements": elements}

    # Generate one reading and send the complete submodel to the AAS server via PUT
    def push(self):
        with self._lock:
            reading = self.step()
            ts = _ts()
            body = self._build_submodel(reading, ts)
            print(f"[{PLOT_ID}Sim][{ts}] Pushing submodel to {SUBMODEL_URL}: {reading}", flush=True)
            try:
                r = requests.put(SUBMODEL_URL, json=body, timeout=10)
                if r.ok:
                    print(f"[{PLOT_ID}Sim][{ts}] PUT OK (HTTP {r.status_code})", flush=True)
                else:
                    print(f"[{PLOT_ID}Sim][{ts}] PUT failed: HTTP {r.status_code} {r.text[:200]}", flush=True)
            except requests.RequestException as e:
                print(f"[{PLOT_ID}Sim][{ts}] PUT error: {e}", flush=True)

    # Wait until the measurement submodel of the plot has been created on the AAS server
    def wait_for_submodel(self, retries=120, delay=5):
        for i in range(retries):
            try:
                r = requests.get(SUBMODEL_URL, timeout=10)
                if r.status_code == 200:
                    print(f"[{PLOT_ID}Sim] AAS submodel ready", flush=True)
                    return
            except (requests.ConnectionError, requests.ReadTimeout):
                pass
            print(f"[{PLOT_ID}Sim] Waiting for the AAS submodel ({i+1}/{retries})...", flush=True)
            time.sleep(delay)
        print(f"[{PLOT_ID}Sim] AAS submodel not available, continuing anyway", flush=True)

    # Continuous loop: push readings every SYNC_INTERVAL_SECONDS
    def run_loop(self):
        self.wait_for_submodel()
        print(f"[{PLOT_ID}Sim][{_ts()}] Starting simulation loop (interval={SYNC_INTERVAL_SECONDS}s)", flush=True)
        while self._running:
            self.push()
            time.sleep(SYNC_INTERVAL_SECONDS)

    # Set the conditions that favour a disease in the plot
    def inject_disease(self, disease):
        self._status = disease
        print(f"[{PLOT_ID}Sim] Conditions injected: {disease}", flush=True)

    # Restore the normal conditions of the plot
    def clear_disease(self):
        self._status = HEALTHY
        self._floodwater = random.uniform(6.0, 9.0)
        print(f"[{PLOT_ID}Sim] Conditions cleared, plot is back to normal", flush=True)

    def status(self):
        return self._status

    def stop(self):
        self._running = False


sim = SimulatedRicePlot()

# HTTP endpoints

@app.route('/health', methods=['GET'])
def health():
    return jsonify({"plot_id": PLOT_ID, "status": "running", "plot_status": sim.status()})


@app.route('/inject_disease', methods=['POST'])
def inject_disease():
    data = request.get_json(force=True, silent=True)
    diseases = [s for s in STATUSES if s != HEALTHY]
    if data and data.get("disease") in diseases:
        sim.inject_disease(data["disease"])
        return jsonify({"status": "disease_injected", "plot_id": PLOT_ID, "disease": data["disease"]})
    return jsonify({"error": f"disease must be one of {diseases}"}), 400


@app.route('/clear_disease', methods=['POST'])
def clear_disease():
    sim.clear_disease()
    return jsonify({"status": "disease_cleared", "plot_id": PLOT_ID})


@app.route('/stop', methods=['POST'])
def stop_sim():
    sim.stop()
    return jsonify({"status": "stopped"})


if __name__ == '__main__':
    threading.Thread(target=sim.run_loop, daemon=True).start()
    print(f"[{PLOT_ID}Sim][{_ts()}] Starting Flask on port {SIMULATOR_PORT}, pushing to {SUBMODEL_URL}", flush=True)
    app.run(host='0.0.0.0', port=SIMULATOR_PORT, debug=False)
