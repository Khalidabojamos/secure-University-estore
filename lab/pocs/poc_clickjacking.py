import urllib.request

url = "http://127.0.0.1:8000/"
with urllib.request.urlopen(url, timeout=5) as resp:
    headers = dict(resp.headers)
    print("Status:", resp.status)
    print("X-Frame-Options:", headers.get("X-Frame-Options"))
    print("Content-Security-Policy:", headers.get("Content-Security-Policy"))

html_poc = """<!doctype html>
<html>
<head><meta charset="utf-8"><title>Clickjacking PoC</title></head>
<body>
  <h3>Clickjacking Frame Test (Local Lab Only)</h3>
  <iframe src="http://127.0.0.1:8000/" width="900" height="500"></iframe>
</body>
</html>
"""

with open("lab/pocs/clickjacking_test.html", "w", encoding="utf-8") as f:
    f.write(html_poc)

print("Wrote lab/pocs/clickjacking_test.html")
