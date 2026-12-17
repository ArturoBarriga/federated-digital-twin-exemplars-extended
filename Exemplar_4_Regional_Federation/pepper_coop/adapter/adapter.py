
# Adapter of the pepper cooperative: maps the AAS of the cooperative DT onto
# the NGSI-LD entities of its plot DTs, in both directions.

import os
import json
import base64
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse
import requests

NGSILD_URL = os.getenv("NGSILD_URL", "http://pepper-orion-ld:1026")
COOP_AAS_URL = os.getenv("COOP_AAS_URL", "http://pepper-coop-aas:8081")
COOPERATIVE_ID = os.getenv("COOPERATIVE_ID", "pepper_cooperative")
PLOT_IDS = [p for p in os.getenv("PLOT_IDS", "pepper_plot_1,pepper_plot_2,pepper_plot_3").split(",") if p]
HEALTHY = os.getenv("HEALTHY_LABEL", "no_disease")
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

def _get_val(attr):
    if isinstance(attr, dict):
        return attr.get("value", attr)
    return attr


# NGSI-LD adapter of the pepper cooperative, on-demand REST server
class NGSILDAdapter:
    def __init__(self):
        self._notify_url = (
            f"{COOP_AAS_URL}/submodels/{_encode_id(COOP_SM_ID)}"
            f"/submodel-elements/notify_outbreak/invoke"
        )

    def _attrs_url(self, plot_id):
        return f"{NGSILD_URL}/ngsi-ld/v1/entities/urn:ngsi-ld:AgriParcel:{plot_id}/attrs/"

    # AAS → NGSI-LD: write an alert of the cooperative DT to the alert attributes of a plot entity
    def write_alert_to_twin(self, plot_id, disease, source, issued_at) -> bool:
        attrs = {
            "alertDisease": {"type": "Property", "value": disease},
            "alertSource": {"type": "Property", "value": source},
            "alertIssuedAt": {"type": "Property", "value": issued_at},
            "alertAcknowledged": {"type": "Property", "value": False},
        }
        try:
            r = requests.patch(self._attrs_url(plot_id), json=attrs, timeout=10)
            r.raise_for_status()
            print(f"[NGSILDAdapter] Alert written to {plot_id}: disease={disease}, source={source}", flush=True)
            return True
        except Exception as e:
            print(f"[NGSILDAdapter] alert write failed for {plot_id}: {e}", flush=True)
            return False

    # NGSI-LD → AAS: map the notification of a plot entity onto the notify_outbreak operation
    def notify_cooperative(self, entity: dict):
        plot_id = str(entity.get("id", "")).split(":")[-1]
        status = _get_val(entity.get("healthStatus", ""))
        if plot_id not in PLOT_IDS or not status or status == HEALTHY:
            return None
        body = {
            "inputArguments": [
                _op_var("plot_id", plot_id),
                _op_var("disease", status),
                _op_var("detected_at", _get_val(entity.get("dateAssessed", ""))),
            ]
        }
        try:
            r = requests.post(self._notify_url, json=body, timeout=110)
            print(f"[NGSILDAdapter] notify_outbreak invoked for {plot_id}: disease={status} (HTTP {r.status_code})", flush=True)
            if r.status_code != 200:
                return None
            outputs = _read_args({"inputArguments": r.json().get("outputArguments", [])})
            return {"plot_id": plot_id, "disease": status, **outputs}
        except Exception as e:
            print(f"[NGSILDAdapter] notification failed for {plot_id}: {e}", flush=True)
            return None


# HTTP request handler for NGSI-LD adapter endpoints
class RequestHandler(BaseHTTPRequestHandler):
    adapter: NGSILDAdapter = None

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
        print(f"[NGSILDAdapter] {args[0]} {args[1]} {args[2]}", flush=True)


if __name__ == "__main__":
    adapter = NGSILDAdapter()
    RequestHandler.adapter = adapter
    server = ThreadingHTTPServer(("0.0.0.0", ADAPTER_PORT), RequestHandler)
    print(f"[NGSILDAdapter] Listening on port {ADAPTER_PORT}, waiting for requests of the cooperative DT and the plot DTs", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
