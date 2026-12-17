import json
import urllib.error
import urllib.request

url = "http://127.0.0.1:8000/api/reviews/"
payload = {
    "product_id": 1,
    "customer_id": 1,
    "rating": 5,
    "body": "CSRF PoC test review"
}

req = urllib.request.Request(
    url,
    data=json.dumps(payload).encode("utf-8"),
    headers={
        "Content-Type": "application/json",
        "Origin": "http://evil-lab.local"
    },
    method="POST"
)

try:
    with urllib.request.urlopen(req, timeout=5) as resp:
        print("Status:", resp.status)
        print("Response:", resp.read().decode("utf-8", errors="replace"))
except urllib.error.HTTPError as e:
    print("HTTP Status:", e.code)
    print("Response:", e.read().decode("utf-8", errors="replace"))
