import json
import urllib.error
import urllib.request

url = "http://127.0.0.1:8000/api/orders/"

def post_order(payload, origin="http://evil-lab.local"):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Origin": origin,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")

# 1) Create order specifying an explicit user_id without authentication/session
status1, body1 = post_order({"product_id": 61, "quantity": 1, "user_id": 2})
print("Explicit user_id -> Status:", status1, "| Body:", body1)

# 2) Create order omitting user_id (defaults to Users.objects.first())
status2, body2 = post_order({"product_id": 61, "quantity": 1})
print("Default first user -> Status:", status2, "| Body:", body2)

