import json, os, hmac, hashlib
from http.server import HTTPServer, BaseHTTPRequestHandler
import urllib.request

SECRET = os.environ.get("PAYLAB_WEBHOOK_SECRET", "change-me-webhook-secret").encode()
APP_WEBHOOK_URL = os.environ.get("APP_WEBHOOK_URL", "http://web:8000/api/payments/webhook/")

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        if self.path == "/pay":
            data = json.loads(body or b"{}")
            event_payload = json.dumps({
                "event_id": data.get("event_id", "evt-demo-1"),
                "order_id": data.get("order_id", 1),
                "amount": data.get("amount", "10.00"),
                "status": "PAID"
            }).encode()
            sig = hmac.new(SECRET, event_payload, hashlib.sha256).hexdigest()
            req = urllib.request.Request(
                APP_WEBHOOK_URL,
                data=event_payload,
                headers={"Content-Type": "application/json", "X-PayLab-Signature": sig},
                method="POST"
            )
            try:
                with urllib.request.urlopen(req, timeout=5) as resp:
                    res_body = resp.read()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(res_body)
            except Exception as e:
                self.send_response(502)
                self.end_headers()
                self.wfile.write(str(e).encode())
        else:
            self.send_response(404)
            self.end_headers()

    def do_GET(self):
        if self.path == "/health":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"paylab_ok"}')
        else:
            self.send_response(404)
            self.end_headers()

HTTPServer(("0.0.0.0", 8081), Handler).serve_forever()
