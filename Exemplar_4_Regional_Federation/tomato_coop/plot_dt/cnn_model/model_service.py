
# Loads a persisted Convolutional Neural Network (cnn-model.onnx) trained on
# tomato leaf images.  Expects one 3x64x64 tensor per image (already prepared
# by the preprocessor service) and returns one label per image, named with the
# vocabulary of the tomato cooperative:
#  healthy → no symptoms,  spotted_wilt → tomato spotted wilt virus,  late_blight → late blight

from datetime import datetime, timezone
import numpy as np
import onnxruntime as ort
from flask import Flask, request, jsonify

app = Flask(__name__)

def _ts():
    return datetime.now(timezone.utc).isoformat()

# Load the trained CNN (persisted in ONNX format)
OPTIONS = ort.SessionOptions()
OPTIONS.intra_op_num_threads = 1
SESSION = ort.InferenceSession("data/cnn-model.onnx", sess_options=OPTIONS, providers=["CPUExecutionProvider"])
print(f"[CNN Model][{_ts()}] Model loaded successfully from data/cnn-model.onnx", flush=True)

# Labels matching the model's output classes
MODEL_LABELS = ['healthy', 'spotted_wilt', 'late_blight']
print(f"[CNN Model][{_ts()}] Labels: {MODEL_LABELS}", flush=True)


@app.route('/predict', methods=['POST'])
def predict():
    t0 = datetime.now(timezone.utc)
    req_json = request.get_json()
    modelInput = np.asarray(req_json['modelInput'], dtype=np.float32)

    print(f"[CNN Model][{_ts()}] Received from PlotService: {modelInput.shape[0]} tensors "
          f"of shape {tuple(modelInput.shape[1:])}", flush=True)

    logits = SESSION.run(None, {"input": modelInput})[0]
    exp = np.exp(logits - logits.max(axis=1, keepdims=True))
    probabilities = exp / exp.sum(axis=1, keepdims=True)

    output = []
    for i, row in enumerate(probabilities):
        label = MODEL_LABELS[int(row.argmax())]
        output.append({"label": label, "confidence": round(float(row.max()), 4)})
        print(f"[CNN Model][{_ts()}]   image {i}: label=\"{label}\" confidence={row.max():.4f}", flush=True)

    elapsed = (datetime.now(timezone.utc) - t0).total_seconds()
    print(f"[CNN Model][{_ts()}] Prediction finished (took {elapsed*1000:.1f}ms)", flush=True)
    return jsonify(status='HTTP 200 OK status code', output=output)


@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": "ok"})


if __name__ == '__main__':
    print(f"[CNN Model][{_ts()}] Starting on port 8000", flush=True)
    app.run(host='0.0.0.0', port=8000, debug=False)
