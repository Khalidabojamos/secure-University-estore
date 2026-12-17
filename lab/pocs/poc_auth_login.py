import json
import urllib.error
import urllib.request

url = "http://127.0.0.1:8000/api/auth/login/"

def attempt_login(email, password):
    payload = {"email": email, "password": password}
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")

for i in range(3):
    status, body = attempt_login("test@example.local", "Pass1234!")
    print(f"Attempt {i+1} -> Status: {status} | Body: {body}")
