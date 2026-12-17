
# Receives the latest leaf images of the tomato plot DT (base64-encoded JPEG),
# decodes them, resizes them to the input size of the CNN, normalises their
# pixels, and returns one tensor per image ready for the CNN.

import io
import base64
from datetime import datetime, timezone
import numpy as np
from PIL import Image
from flask import Flask, request, jsonify

app = Flask(__name__)

INPUT_SIZE = 64                  # the CNN expects 64x64 RGB images
MEAN = (0.5, 0.5, 0.5)           # per-channel normalisation, pixels scaled to [0, 1] first
STD = (0.5, 0.5, 0.5)


def _ts():
    return datetime.now(timezone.utc).isoformat()


# Convert one encoded image into a normalised tensor of shape (3, 64, 64)
def prepare_image(image_bytes):
    image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    image = image.resize((INPUT_SIZE, INPUT_SIZE), Image.BILINEAR)
    pixels = np.asarray(image, dtype=np.float32) / 255.0
    pixels = (pixels - np.array(MEAN, dtype=np.float32)) / np.array(STD, dtype=np.float32)
    return np.transpose(pixels, (2, 0, 1))


@app.route("/preprocess", methods=["POST"])
def preprocess():
    t0 = datetime.now(timezone.utc)
    body = request.get_json(silent=True)
    if not body or not body.get("images"):
        return jsonify({"error": "Empty request body or no images"}), 400

    images = body["images"]
    print(f"[Preprocessor][{_ts()}] Received {len(images)} images from PlotService", flush=True)

    tensors = []
    for i, encoded in enumerate(images):
        try:
            raw = base64.b64decode(encoded)
            original = Image.open(io.BytesIO(raw)).size
            tensor = prepare_image(raw)
        except Exception as e:
            return jsonify({"error": f"Invalid image {i}: {e}"}), 400
        tensors.append(np.round(tensor, 4).tolist())
        print(f"[Preprocessor][{_ts()}]   image {i}: {original[0]}x{original[1]} JPEG "
              f"→ {tensor.shape[0]}x{tensor.shape[1]}x{tensor.shape[2]} tensor "
              f"(range [{tensor.min():.2f},{tensor.max():.2f}])", flush=True)

    result = {"modelInput": tensors}
    elapsed = (datetime.now(timezone.utc) - t0).total_seconds()
    print(f"[Preprocessor][{_ts()}] Returning {len(tensors)} tensors to PlotService  (took {elapsed*1000:.1f}ms)", flush=True)
    return jsonify(result)


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    print(f"[Preprocessor][{_ts()}] Starting on port 8000", flush=True)
    app.run(host="0.0.0.0", port=8000, debug=False)
