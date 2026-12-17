import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request

url = "http://127.0.0.1:8000/api/payments/webhook/"
secret = os.environ.get("PAYLAB_WEBHOOK_SECRET", "change-me-webhook-secret").encode()

payload_dict = {
    "event_id": "evt_m3_test_314",
    "order_id": 314,
    "amount": 0.01,
}
raw_body = json.dumps(payload_dict).encode("utf-8")
sig = hmac.new(secret, raw_body, hashlib.sha256).hexdigest()

req = urllib.request.Request(
    url,
    data=raw_body,
    headers={
        "Content-Type": "application/json",
        "X-PayLab-Signature": sig,
    },
    method="POST",
)

try:
    with urllib.request.urlopen(req, timeout=5) as resp:
        print("Status:", resp.status)
        print("Response:", resp.read().decode("utf-8", errors="replace"))
except urllib.error.HTTPError as e:
    print("HTTP Status:", e.code)
    print("Response:", e.read().decode("utf-8", errors="replace"))
