
# Receives the latest measurements of the pepper plot DT, applies min-max
# normalisation using pre-defined bounds, and returns a single-row array
# ready for the SVM.

from flask import Flask, request, jsonify
from datetime import datetime, timezone

app = Flask(__name__)

# Feature order expected by the SVM (must match training order)
FEATURE_NAMES = [
    "airTemperature",
    "relativeHumidity",
    "soilMoisture",
    "leafTemperature",
    "leafWetness",
]

MIN_MAX = {
    "airTemperature":    (0.0, 45.0),    # °C,  0 – 45
    "relativeHumidity":  (0.0, 100.0),   # %,   0 – 100
    "soilMoisture":      (0.0, 60.0),    # %,   0 – 60
    "leafTemperature":   (0.0, 50.0),    # °C,  0 – 50
    "leafWetness":       (0.0, 100.0),   # %,   0 – 100
}

def _ts():
    return datetime.now(timezone.utc).isoformat()


# Convert one reading into the normalised feature array of the SVM
def prepare(reading):
    features = []
    for name in FEATURE_NAMES:
        _min, _max = MIN_MAX[name]
        features.append(round((float(reading[name]) - _min) / (_max - _min), 6))
    return features


@app.route("/preprocess", methods=["POST"])
def preprocess():
    t0 = datetime.now(timezone.utc)
    body = request.get_json(silent=True)
    if not body:
        return jsonify({"error": "Empty request body"}), 400

    print(f"[Preprocessor][{_ts()}] Received from PlotService: {body}", flush=True)

    for name in FEATURE_NAMES:
        if body.get(name) is None:
            return jsonify({"error": f"Missing measurement: {name}"}), 400
    try:
        features = prepare(body)
    except (ValueError, TypeError) as e:
        return jsonify({"error": f"Invalid measurement: {e}"}), 400

    for name, value in zip(FEATURE_NAMES, features):
        _min, _max = MIN_MAX[name]
        print(f"[Preprocessor][{_ts()}]   {name} → {value:.6f}  (range [{_min},{_max}])", flush=True)

    result = {"modelInput": features}
    elapsed = (datetime.now(timezone.utc) - t0).total_seconds()
    print(f"[Preprocessor][{_ts()}] Returning to PlotService: {result}  (took {elapsed*1000:.1f}ms)", flush=True)
    return jsonify(result)


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    print(f"[Preprocessor][{_ts()}] Starting on port 8000", flush=True)
    app.run(host="0.0.0.0", port=8000, debug=False)
