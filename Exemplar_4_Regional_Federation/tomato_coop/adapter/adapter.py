
# Adapter of the tomato cooperative: maps the AAS of the cooperative DT onto
# the Eclipse Ditto things of its plot DTs, in both directions.

import os
import json
import base64
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse
import requests

DITTO_URL = os.getenv("DITTO_URL", "http://tomato-ditto-gateway:8080")
COOP_AAS_URL = os.getenv("COOP_AAS_URL", "http://tomato-coop-aas:8081")
COOPERATIVE_ID = os.getenv("COOPERATIVE_ID", "tomato_cooperative")
NAMESPACE = os.getenv("NAMESPACE", "edt")
PLOT_IDS = [p for p in os.getenv("PLOT_IDS", "tomato_plot_1,tomato_plot_2,tomato_plot_3,tomato_plot_4").split(",") if p]
HEALTHY = os.getenv("HEALTHY_LABEL", "healthy")
ADAPTER_PORT = int(os.getenv("ADAPTER_PORT", "8001"))
COOP_SM_ID = f"https://edt.local/aas/{COOPERATIVE_ID}/submodels/outbreak_alerts"


def _encode_id(id_str: str) -> str:
    return base64.urlsafe_b64encode(id_str.encode()).decode().rstrip("=")

def _decode_id(encoded: str) -> str:
    return base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()

def _op_var(id_short, value, value_type="xs:string"):
    return {"value": {"idShort": id_short, "modelType": "Property", "valueType": value_type, "value": value}}

def _read_args(body):
    args = body.get("inputArguments", []) if isinstance(body, dict) else body
    values = {}
    for arg in args or []:
        prop = arg.get("value", {}) if isinstance(arg, dict) else {}
        if isinstance(prop, dict) and prop.get("idShort"):
            values[prop["idShort"]] = prop.get("value")
    return values


# Ditto adapter of the tomato cooperative, on-demand REST server.
class DittoAdapter:
    def __init__(self):
        self._headers = {"x-ditto-pre-authenticated": "nginx:ditto"}
        self._notify_url = (
            f"{COOP_AAS_URL}/submodels/{_encode_id(COOP_SM_ID)}"
            f"/submodel-elements/notify_outbreak/invoke"
        )

    def _thing_url(self, plot_id):
        return f"{DITTO_URL}/api/2/things/{NAMESPACE}:{plot_id}"

    # AAS → Ditto: write an alert of the cooperative DT to the alert feature of a plot thing
    def write_alert_to_twin(self, plot_id, disease, source, issued_at) -> bool:
        feature = {
            "properties": {
                "disease": disease,
                "source": source,
                "issued_at": issued_at,
                "acknowledged": False,
            }
        }
        url = f"{self._thing_url(plot_id)}/features/alert"
        try:
            r = requests.put(url, json=feature, headers=self._headers, timeout=10)
            r.raise_for_status()
            print(f"[DittoAdapter] Alert written to {plot_id}: disease={disease}, source={source}", flush=True)
            return True
        except Exception as e:
            print(f"[DittoAdapter] alert write failed for {plot_id}: {e}", flush=True)
            return False

    # Ditto → AAS: map the notification of a plot thing onto the notify_outbreak operation
    def notify_cooperative(self, thing: dict):
        plot_id = thing.get("thingId", "").split(":")[-1]
        props = thing.get("features", {}).get("health", {}).get("properties", {})
        status = props.get("status", "")
        if plot_id not in PLOT_IDS or not status or status == HEALTHY:
            return None
        body = {
            "inputArguments": [
                _op_var("plot_id", plot_id),
                _op_var("disease", status),
                _op_var("detected_at", props.get("assessed_at", "")),
            ]
        }
        try:
            r = requests.post(self._notify_url, json=body, timeout=110)
            print(f"[DittoAdapter] notify_outbreak invoked for {plot_id}: disease={status} (HTTP {r.status_code})", flush=True)
            if r.status_code != 200:
                return None
            outputs = _read_args({"inputArguments": r.json().get("outputArguments", [])})
            return {"plot_id": plot_id, "disease": status, **outputs}
        except Exception as e:
            print(f"[DittoAdapter] notification failed for {plot_id}: {e}", flush=True)
            return None


# HTTP request handler for Ditto adapter endpoints
class RequestHandler(BaseHTTPRequestHandler):
    adapter: DittoAdapter = None

    def _send_json(self, code, data):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def _read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(length)) if length else {}

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._send_json(200, {"status": "ok", "cooperative": COOPERATIVE_ID, "plots": PLOT_IDS})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        parts = urlparse(self.path).path.strip("/").split("/")
        body = self._read_json()

        if parts == ["notification"]:
            result = self.adapter.notify_cooperative(body)
            if result:
                self._send_json(200, result)
            else:
                self._send_json(502, {"error": "notification not delivered"})

        elif len(parts) == 5 and parts[0] == "submodels" and parts[2:] == ["submodel-elements", "alert", "invoke"]:
            plot_id = _decode_id(parts[1]).split("/aas/")[-1].split("/")[0]
            if plot_id not in PLOT_IDS:
                self._send_json(404, {"error": f"unknown plot {plot_id}"})
                return
            args = _read_args(body)
            ok = self.adapter.write_alert_to_twin(
                plot_id, args.get("disease", ""), args.get("source", ""), args.get("issued_at", "")
            )
            self._send_json(200, {
                "executionState": "Completed" if ok else "Failed",
                "success": ok,
                "outputArguments": [_op_var("status", "alerted" if ok else "failed")],
            })
        else:
            self._send_json(404, {"error": "not found"})

    def log_message(self, format, *args):
        print(f"[DittoAdapter] {args[0]} {args[1]} {args[2]}", flush=True)


if __name__ == "__main__":
    adapter = DittoAdapter()
    RequestHandler.adapter = adapter
    server = ThreadingHTTPServer(("0.0.0.0", ADAPTER_PORT), RequestHandler)
    print(f"[DittoAdapter] Listening on port {ADAPTER_PORT}, waiting for requests of the cooperative DT and the plot DTs", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
