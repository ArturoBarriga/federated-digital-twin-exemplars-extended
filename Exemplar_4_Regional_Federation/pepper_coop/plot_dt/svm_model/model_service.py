
# Loads a persisted scikit-learn Support Vector Machine (svm-model.pkl) trained on
# the measurements of pepper plots.  Expects a single-row 5-feature input array
# (already normalised by the preprocessor service) and returns a label, named
# with the vocabulary of the pepper cooperative:
#  0 means no_disease,  1 means TSWV,  2 means PMMoV


from flask import Flask, request, jsonify
import joblib
from datetime import datetime, timezone

app = Flask(__name__)

def _ts():
    return datetime.now(timezone.utc).isoformat()

# Load the trained SVM classifier (persisted with joblib)
MODEL = joblib.load('data/svm-model.pkl')
print(f"[SVM Model][{_ts()}] Model loaded successfully from data/svm-model.pkl", flush=True)

# Labels matching the model's output classes
MODEL_LABELS = ['no_disease', 'TSWV', 'PMMoV']
print(f"[SVM Model][{_ts()}] Labels: {MODEL_LABELS}", flush=True)


@app.route('/predict', methods=['POST'])
def predict():
    t0 = datetime.now(timezone.utc)
    req_json = request.get_json()
    modelInput = req_json['modelInput']

    print(f"[SVM Model][{_ts()}] Received from PlotService: {modelInput}", flush=True)

    seq_predictions = MODEL.predict([modelInput])
    label = MODEL_LABELS[int(seq_predictions[0])]

    elapsed = (datetime.now(timezone.utc) - t0).total_seconds()
    print(f"[SVM Model][{_ts()}] Prediction: class={int(seq_predictions[0])} label=\"{label}\" (took {elapsed*1000:.1f}ms)", flush=True)
    return jsonify(status='HTTP 200 OK status code', output=label)


@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": "ok"})


if __name__ == '__main__':
    print(f"[SVM Model][{_ts()}] Starting on port 8000", flush=True)
    app.run(host='0.0.0.0', port=8000, debug=False)
