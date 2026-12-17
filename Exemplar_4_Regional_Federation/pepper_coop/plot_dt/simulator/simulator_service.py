
# Simulated sensors of a pepper plot.
#
# Each pepper plot runs one instance. It:
#   1. Generates the readings of five sensors every 5 minutes: air temperature,
#      relative humidity, soil moisture, leaf temperature, and leaf wetness
#   2. Pushes the readings to its plot DT (NGSI-LD entity in FIWARE Orion-LD)
#   3. Exposes /inject_disease and /clear_disease to enable testing
#

import os
import math
import random
import time
import threading
from datetime import datetime, timedelta, timezone
import requests
from flask import Flask, jsonify, request

SIMULATOR_PORT = int(os.environ.get("SIMULATOR_PORT", "5012"))
SYNC_INTERVAL_SECONDS = float(os.environ.get("SYNC_INTERVAL_SECONDS", "300"))
PLOT_ID = os.environ.get("PLOT_ID", "pepper_plot_1")
ENTITY_ID = os.environ.get("ENTITY_ID", f"urn:ngsi-ld:AgriParcel:{PLOT_ID}")
NGSILD_URL = os.environ.get("NGSILD_URL", "http://pepper-orion-ld:1026")
ATTRS_URL = f"{NGSILD_URL}/ngsi-ld/v1/entities/{ENTITY_ID}/attrs/"
HEALTHY = "no_disease"
STATUSES = ["no_disease", "TSWV", "PMMoV"]
SAMPLE_PERIOD_MINUTES = 5

# Leaf-air temperature difference (°C) and soil moisture (%) of each health status
LEAF_AIR_DIFFERENCE = {"no_disease": (-3.0, -0.9), "PMMoV": (0.3, 1.5), "TSWV": (2.2, 4.5)}
SOIL_MOISTURE = {"no_disease": (22.0, 33.0), "PMMoV": (30.0, 39.0), "TSWV": (34.0, 46.0)}

app = Flask(__name__)


def _ts():
    return datetime.now(timezone.utc).isoformat()


# Simulates air temperature, relative humidity, soil moisture, leaf temperature, and leaf wetness sensors
class SimulatedPepperPlot:

    def __init__(self):
        self._status = HEALTHY
        self._time = datetime.now(timezone.utc)
        self._air_offset = random.uniform(-1.5, 1.5)
        self._soil_moisture = random.uniform(*SOIL_MOISTURE[self._status])
        self._running = True
        self._lock = threading.Lock()

    # Advance the simulated clock by one sample period and return the new reading
    def step(self):
        self._time += timedelta(minutes=SAMPLE_PERIOD_MINUTES)
        hour = self._time.hour + self._time.minute / 60.0

        # Air temperature follows a diurnal cycle with its maximum in the afternoon
        air_temperature = 22.0 + self._air_offset + 8.0 * math.sin((hour - 9.0) / 24.0 * 2 * math.pi)
        air_temperature += random.uniform(-0.8, 0.8)

        # Relative humidity, inverse to temperature
        relative_humidity = 62.0 - 2.2 * (air_temperature - 22.0) + random.uniform(-5.0, 5.0)
        relative_humidity = max(30.0, min(92.0, relative_humidity))

        # Leaf wetness: dew at the end of the night, dry leaves during the day
        if 3.0 <= hour < 7.0:
            leaf_wetness = random.uniform(35.0, 80.0)
        else:
            leaf_wetness = random.uniform(0.0, 15.0)

        # Soil moisture, random walk within the range of the health status
        low, high = SOIL_MOISTURE[self._status]
        self._soil_moisture += random.uniform(-0.4, 0.4)
        self._soil_moisture = max(low, min(high, self._soil_moisture))

        # Leaf temperature, relative to the air temperature
        leaf_temperature = air_temperature + random.uniform(*LEAF_AIR_DIFFERENCE[self._status])

        return {
            "airTemperature": round(air_temperature, 1),
            "relativeHumidity": round(relative_humidity, 1),
            "soilMoisture": round(self._soil_moisture, 1),
            "leafTemperature": round(leaf_temperature, 1),
            "leafWetness": round(leaf_wetness, 1),
        }

    # Wait until the entity of the plot has been created on Orion-LD
    def wait_for_entity(self, retries=120, delay=5):
        for i in range(retries):
            try:
                r = requests.get(f"{NGSILD_URL}/ngsi-ld/v1/entities/{ENTITY_ID}", timeout=10)
                if r.status_code == 200:
                    print(f"[{PLOT_ID}Sim] NGSI-LD entity ready", flush=True)
                    return
            except (requests.ConnectionError, requests.ReadTimeout):
                pass
            print(f"[{PLOT_ID}Sim] Waiting for the NGSI-LD entity ({i+1}/{retries})...", flush=True)
            time.sleep(delay)
        print(f"[{PLOT_ID}Sim] NGSI-LD entity not available, continuing anyway", flush=True)

    # Generate one reading and PATCH the attributes of the entity
    def push(self):
        with self._lock:
            reading = self.step()
            ts = _ts()
            # Build NGSI-LD attributes for the five sensors
            attrs = {name: {"type": "Property", "value": value} for name, value in reading.items()}
            attrs["dateObserved"] = {"type": "Property", "value": ts}
            try:
                r = requests.patch(ATTRS_URL, json=attrs, timeout=10)
                print(
                    f"[{PLOT_ID}Sim][{ts}] Pushed to Orion-LD ({ENTITY_ID}): "
                    f"{reading} (HTTP {r.status_code})",
                    flush=True,
                )
            except Exception as e:
                print(f"[{PLOT_ID}Sim][{ts}] Push error: {e}", flush=True)

    # Continuous loop: push readings every SYNC_INTERVAL_SECONDS
    def run_loop(self):
        self.wait_for_entity()
        print(f"[{PLOT_ID}Sim] Starting (interval={SYNC_INTERVAL_SECONDS}s, Orion-LD={NGSILD_URL})", flush=True)
        while self._running:
            self.push()
            time.sleep(SYNC_INTERVAL_SECONDS)

    # Infect the plot with a disease and send a new reading straight away
    def inject_disease(self, disease):
        self._status = disease
        self._soil_moisture = random.uniform(*SOIL_MOISTURE[disease])
        print(f"[{PLOT_ID}Sim] Disease injected: {disease}", flush=True)
        self.push()

    # Restore the healthy status and send a new reading straight away
    def clear_disease(self):
        self._status = HEALTHY
        self._soil_moisture = random.uniform(*SOIL_MOISTURE[HEALTHY])
        print(f"[{PLOT_ID}Sim] Disease cleared, plot is healthy again", flush=True)
        self.push()

    def status(self):
        return self._status

    def stop(self):
        self._running = False


sim = SimulatedPepperPlot()

# HTTP endpoints

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"plot_id": PLOT_ID, "status": "running", "plot_status": sim.status()})


@app.route("/inject_disease", methods=["POST"])
def inject_disease():
    data = request.get_json(force=True, silent=True)
    diseases = [s for s in STATUSES if s != HEALTHY]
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
    print(f"[{PLOT_ID}Sim]   Target NGSI-LD entity: {ENTITY_ID}", flush=True)
    app.run(host="0.0.0.0", port=SIMULATOR_PORT, debug=False)
