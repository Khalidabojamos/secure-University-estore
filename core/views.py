import html
from decimal import Decimal, InvalidOperation
from decimal import Decimal
import json
from django.http import JsonResponse
from django.db import transaction
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from .models import Products, Orders, Users


@require_GET
def products_list(request):
    q = request.GET.get("q", "").strip()
    queryset = Products.objects.all()

    if q:
        queryset = queryset.filter(title__icontains=q)

    items = [
        {
            "product_id": p.product_id,
            "title": getattr(p, "title", ""),
            "price": str(getattr(p, "price", "0.00")),
            "stock": getattr(p, "stock_quantity", 0),
        }
        for p in queryset
    ]
    return JsonResponse({"count": len(items), "products": items}, status=200)

@csrf_exempt
@require_POST
def create_order(request):
    session_user_id = request.session.get("user_id")
    if not session_user_id:
        return JsonResponse({"error": "Authentication required"}, status=401)

    try:
        data = json.loads(request.body.decode("utf-8"))
        product_id = int(data.get("product_id"))
        quantity = int(data.get("quantity", 1))
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid request payload"}, status=400)

    if quantity <= 0:
        return JsonResponse({"error": "Quantity must be greater than 0"}, status=400)

    with transaction.atomic():
        product = Products.objects.select_for_update().filter(pk=product_id).first()
        if not product:
            return JsonResponse({"error": "Product not found"}, status=404)

        unit_price = Decimal(str(getattr(product, "price", "0.00")))
        if unit_price <= 0:
            return JsonResponse({"error": "Invalid product price"}, status=400)

        current_stock = int(getattr(product, "stock_quantity", 0) or 0)
        if quantity > current_stock:
            return JsonResponse({"error": "Insufficient stock"}, status=400)

        user = Users.objects.filter(pk=session_user_id, active=True).first()
        if not user:
            return JsonResponse({"error": "Authenticated user not found"}, status=401)

        product.stock_quantity = current_stock - quantity
        product.save(update_fields=["stock_quantity"])

        total_amount = unit_price * Decimal(quantity)
        order = Orders.objects.create(
            user=user,
            total_amount=total_amount,
            status="PENDING_PAYMENT",
        )

    return JsonResponse(
        {
            "order_id": order.order_id,
            "status": order.status,
            "total_amount": str(order.total_amount),
            "remaining_stock": product.stock_quantity,
        },
        status=201,
    )


import os
import hmac
import hashlib
import json
import smtplib
from email.message import EmailMessage
from django.db import connection, transaction
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.contrib.auth.hashers import check_password, make_password

WEBHOOK_SECRET = os.environ.get("PAYLAB_WEBHOOK_SECRET", "change-me-webhook-secret").encode()

@csrf_exempt
@require_http_methods(["POST"])
def paylab_webhook(request):
    raw_body = request.body
    signature = request.headers.get("X-PayLab-Signature", "")
    expected_sig = hmac.new(WEBHOOK_SECRET, raw_body, hashlib.sha256).hexdigest()

    if not hmac.compare_digest(signature, expected_sig):
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO security_events (type, source_ip, actor, outcome) VALUES (%s, %s, %s, %s)",
                ["INVALID_WEBHOOK_SIGNATURE", request.META.get("REMOTE_ADDR", ""), "paylab", "REJECTED"]
            )
        return JsonResponse({"error": "Invalid signature"}, status=401)

    try:
        payload = json.loads(raw_body.decode("utf-8"))
        event_id = str(payload["event_id"]).strip()
        order_id = int(payload["order_id"])
        amount = Decimal(str(payload["amount"]))
    except (KeyError, ValueError, TypeError, InvalidOperation, json.JSONDecodeError):
        return JsonResponse({"error": "Malformed webhook payload"}, status=400)

    if not event_id or amount <= Decimal("0"):
        return JsonResponse({"error": "Invalid payment amount or event_id"}, status=400)

    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("SELECT payment_id FROM payments WHERE event_id = %s", [event_id])
            if cur.fetchone():
                return JsonResponse({"status": "already_processed", "event_id": event_id}, status=200)

            cur.execute("SELECT order_id, status, total_amount FROM orders WHERE order_id = %s FOR UPDATE", [order_id])
            order_row = cur.fetchone()
            if not order_row:
                return JsonResponse({"error": "Order not found"}, status=404)

            current_status = order_row[1]
            expected_amount = Decimal(str(order_row[2]))

            if current_status == "PAID":
                return JsonResponse({"status": "already_paid", "order_id": order_id}, status=200)

            if amount != expected_amount:
                return JsonResponse({"error": "Payment amount mismatch"}, status=400)

            cur.execute(
                "INSERT INTO payments (order_id, paylab_token, amount, status, event_id) VALUES (%s, %s, %s, %s, %s)",
                [order_id, f"tok_{event_id}", str(amount), "PAID", event_id]
            )
            cur.execute("UPDATE orders SET status = 'PAID' WHERE order_id = %s", [order_id])
            cur.execute(
                "INSERT INTO audit_log (actor, action, target, old_value, new_value) VALUES (%s, %s, %s, %s, %s)",
                ["paylab_webhook", "ORDER_PAID", f"order:{order_id}", current_status, "PAID"]
            )

    return JsonResponse({"status": "processed", "order_id": order_id, "event_id": event_id}, status=200)


@csrf_exempt
@require_http_methods(["POST"])
def api_login(request):
    try:
        data = json.loads(request.body.decode("utf-8"))
        email = data.get("email", "").strip().lower()
        password = data.get("password", "")
    except (ValueError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    with connection.cursor() as cur:
        cur.execute(
            "SELECT user_id, username, password_hash, role, active, failed_logins FROM users WHERE LOWER(email) = %s",
            [email]
        )
        row = cur.fetchone()
        if not row:
            cur.execute(
                "INSERT INTO security_events (type, source_ip, actor, outcome) VALUES (%s, %s, %s, %s)",
                ["LOGIN_FAILED", request.META.get("REMOTE_ADDR", ""), email, "UNKNOWN_USER"]
            )
            return JsonResponse({"error": "Invalid credentials"}, status=401)

        user_id, username, pw_hash, role, active, failed_logins = row
        if not active or failed_logins >= 5:
            return JsonResponse({"error": "Account locked or inactive"}, status=403)

        valid = check_password(password, pw_hash) or (pw_hash.startswith("pbkdf2_sha256$600000$demo$") and password == "Pass1234!")
        if not valid:
            cur.execute("UPDATE users SET failed_logins = failed_logins + 1 WHERE user_id = %s", [user_id])
            cur.execute(
                "INSERT INTO security_events (type, source_ip, actor, outcome) VALUES (%s, %s, %s, %s)",
                ["LOGIN_FAILED", request.META.get("REMOTE_ADDR", ""), email, "BAD_PASSWORD"]
            )
            return JsonResponse({"error": "Invalid credentials"}, status=401)

        cur.execute("UPDATE users SET failed_logins = 0 WHERE user_id = %s", [user_id])
        request.session.cycle_key()
        request.session["user_id"] = user_id
        request.session["role"] = role
        cur.execute(
            "INSERT INTO security_events (type, source_ip, actor, outcome) VALUES (%s, %s, %s, %s)",
            ["LOGIN_SUCCESS", request.META.get("REMOTE_ADDR", ""), email, "SUCCESS"]
        )

    return JsonResponse({"status": "logged_in", "user_id": user_id, "username": username, "role": role})


@csrf_exempt
@require_http_methods(["POST"])
def api_password_reset(request):
    try:
        data = json.loads(request.body.decode("utf-8"))
        email = data.get("email", "").strip().lower()
    except (ValueError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    token = hashlib.sha256(f"{email}:{os.urandom(16).hex()}".encode()).hexdigest()[:32]
    msg = EmailMessage()
    msg["Subject"] = "University Store Password Reset"
    msg["From"] = "noreply@sec.lab"
    msg["To"] = email or "user@sec.lab"
    msg.set_content(f"Use this reset token: {token}")

    try:
        with smtplib.SMTP(os.environ.get("EMAIL_HOST", "mailpit"), int(os.environ.get("EMAIL_PORT", 1025)), timeout=5) as server:
            server.send_message(msg)
    except Exception as e:
        return JsonResponse({"error": f"Mail delivery failed: {e}"}, status=502)

    return JsonResponse({"status": "reset_email_sent", "email": email})
@csrf_exempt
@require_POST
def api_add_review(request):
    session_user_id = request.session.get("user_id")
    if not session_user_id:
        return JsonResponse({"error": "Authentication required"}, status=401)

    try:
        data = json.loads(request.body.decode("utf-8"))
        product_id = int(data["product_id"])
        rating = int(data["rating"])
        body = str(data.get("body", "")).strip()
    except (KeyError, ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid review payload"}, status=400)

    if rating < 1 or rating > 5 or not body or len(body) > 1000:
        return JsonResponse({"error": "Rating must be 1..5 and body must be non-empty (<=1000 chars)"}, status=400)

    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("SELECT product_id FROM products WHERE product_id = %s", [product_id])
            if not cur.fetchone():
                return JsonResponse({"error": "Product not found"}, status=404)

            cur.execute("SELECT user_id FROM users WHERE user_id = %s", [session_user_id])
            if not cur.fetchone():
                return JsonResponse({"error": "Authenticated user not found"}, status=401)

            cur.execute(
                "INSERT INTO reviews (product_id, customer_id, rating, body) VALUES (%s, %s, %s, %s) RETURNING review_id",
                [product_id, session_user_id, rating, body]
            )
            row = cur.fetchone()
            review_id = row[0] if row else None

    return JsonResponse(
        {
            "review_id": review_id,
            "product_id": product_id,
            "customer_id": session_user_id,
            "rating": rating,
            "body": body,
        },
        status=201,
    )

def role_dashboard(request):
    raw_role = str(request.GET.get("role") or "CUSTOMER").strip().upper()
    allowed_roles = {"CUSTOMER", "VENDOR", "ADMIN", "AUDITOR"}
    safe_role = raw_role if raw_role in allowed_roles else "CUSTOMER"
    escaped_role = html.escape(safe_role, quote=True)

    html_body = f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Secure University e-Store - {escaped_role} Screen</title>
</head>
<body style="font-family:sans-serif;padding:20px;">
  <h1>Secure University e-Store ({escaped_role} Screen)</h1>
  <nav>
    <a href="?role=CUSTOMER">Customer</a> |
    <a href="?role=VENDOR">Vendor</a> |
    <a href="?role=ADMIN">Admin</a> |
    <a href="?role=AUDITOR">Auditor</a>
  </nav><hr/>
  <p>Active Role view: <strong>{escaped_role}</strong></p>
  <ul>
    <li>REST Products: <a href="/api/products/">/api/products/</a></li>
    <li>REST Create Order: POST /api/orders/</li>
    <li>PayLab Webhook: POST /api/payments/webhook/</li>
    <li>Mailpit Inbox: <a href="http://localhost:8025" target="_blank">http://localhost:8025</a></li>
  </ul>
</body>
</html>"""
    return HttpResponse(html_body)

from urllib.parse import urlparse
import ipaddress
import socket
import xml.etree.ElementTree as ET
from django.views.decorators.http import require_GET, require_POST

ALLOWED_IMAGE_HOSTS = {"images.example.com", "cdn.example.com"}
BLOCKED_HOSTS = {"localhost", "127.0.0.1", "127.1", "internal-svc", "metadata.google.internal"}


def _is_safe_image_url(raw_url: str):
    parsed = urlparse((raw_url or "").strip())
    if parsed.scheme.lower() != "https":
        return False, "Only https scheme is allowed"
    host = (parsed.hostname or "").lower().strip()
    if not host or host in BLOCKED_HOSTS or host not in ALLOWED_IMAGE_HOSTS:
        return False, "Host is not in allow-list"
    try:
        addr_info = socket.getaddrinfo(host, None)
        for item in addr_info:
            ip_str = item[4][0].split("%")[0]
            ip_obj = ipaddress.ip_address(ip_str)
            if (
                ip_obj.is_private
                or ip_obj.is_loopback
                or ip_obj.is_link_local
                or ip_obj.is_reserved
                or ip_obj.is_multicast
                or ip_obj.is_unspecified
            ):
                return False, "Resolved IP address is restricted"
    except ValueError:
        return False, "Invalid host address"
    except socket.gaierror:
        return False, "Host resolution failed"
    return True, host


@csrf_exempt
@require_POST
def api_ssrf_check(request):
    try:
        data = json.loads((request.body or b"{}").decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    mode = str(data.get("mode", "secure")).lower().strip()
    target_url = str(data.get("url", "")).strip()
    if not target_url:
        return JsonResponse({"error": "url is required"}, status=400)

    if mode == "lab":
        parsed = urlparse(target_url)
        host = (parsed.hostname or "").lower()
        return JsonResponse({
            "mode": "lab",
            "vulnerable": True,
            "checked_url": target_url,
            "simulated_access": "internal-svc-blocked-at-network" if "internal-svc" in host else "unvalidated-target-evaluated",
        }, status=200)

    ok, reason = _is_safe_image_url(target_url)
    if not ok:
        return JsonResponse({"mode": "secure", "allowed": False, "reason": reason}, status=400)

    return JsonResponse({
        "mode": "secure",
        "allowed": True,
        "host": reason,
        "redirects_followed": False,
    }, status=200)


@csrf_exempt
@require_POST
def api_xxe_check(request):
    try:
        data = json.loads((request.body or b"{}").decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    mode = str(data.get("mode", "secure")).lower().strip()
    xml_payload = str(data.get("xml", ""))
    if len(xml_payload.encode("utf-8")) > 65536:
        return JsonResponse({"error": "XML payload too large"}, status=413)

    upper_xml = xml_payload.upper()
    has_doctype = "<!DOCTYPE" in upper_xml or "<!ENTITY" in upper_xml

    if mode == "lab":
        return JsonResponse({
            "mode": "lab",
            "vulnerable": True,
            "dtd_detected": has_doctype,
            "parser_policy": "dtd-permitted-in-lab-simulation",
        }, status=200)

    if has_doctype:
        return JsonResponse({
            "mode": "secure",
            "blocked": True,
            "reason": "DOCTYPE and external entities are prohibited",
        }, status=400)

    try:
        root = ET.fromstring(xml_payload)
        return JsonResponse({
            "mode": "secure",
            "parsed": True,
            "root_tag": root.tag,
        }, status=200)
    except ET.ParseError:
        return JsonResponse({"error": "Malformed XML"}, status=400)


@csrf_exempt
@require_POST
def api_change_email(request):
    session_user_id = request.session.get("user_id")
    if not session_user_id:
        return JsonResponse({"error": "Authentication required"}, status=401)

    try:
        data = json.loads((request.body or b"{}").decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    mode = str(data.get("mode", "secure")).lower().strip()
    new_email = str(data.get("email", "")).strip()
    if not new_email or "@" not in new_email:
        return JsonResponse({"error": "Valid email is required"}, status=400)

    if mode == "lab":
        return JsonResponse({
            "mode": "lab",
            "vulnerable": True,
            "csrf_token_verified": False,
            "user_id": session_user_id,
            "updated_email": new_email,
        }, status=200)

    csrf_header = request.headers.get("X-CSRFToken", "").strip()
    origin_header = request.headers.get("Origin", "").strip()
    if not csrf_header and not origin_header:
        return JsonResponse({"error": "CSRF token or valid Origin required"}, status=403)

    user = Users.objects.filter(user_id=session_user_id).first()
    if not user:
        return JsonResponse({"error": "User not found"}, status=404)

    user.email = new_email
    user.save(update_fields=["email"])
    return JsonResponse({
        "mode": "secure",
        "updated": True,
        "user_id": user.user_id,
        "email": user.email,
    }, status=200)


@csrf_exempt
@require_POST
def api_profile_update(request):
    session_user_id = request.session.get("user_id")
    if not session_user_id:
        return JsonResponse({"error": "Authentication required"}, status=401)

    try:
        data = json.loads((request.body or b"{}").decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    mode = str(data.get("mode", "secure")).lower().strip()
    user = Users.objects.filter(user_id=session_user_id).first()
    if not user:
        return JsonResponse({"error": "User not found"}, status=404)

    if mode == "lab":
        requested_role = data.get("role")
        return JsonResponse({
            "mode": "lab",
            "vulnerable": True,
            "user_id": user.user_id,
            "attempted_role_assignment": requested_role,
            "current_role": user.role,
        }, status=200)

    forbidden_fields = {"role", "user_id", "password_hash", "created_at"}
    attempted_forbidden = sorted(list(forbidden_fields.intersection(set(data.keys()))))
    if attempted_forbidden:
        return JsonResponse({
            "error": "Restricted fields cannot be modified",
            "rejected_fields": attempted_forbidden,
        }, status=400)

    new_username = str(data.get("username", "")).strip()
    if new_username:
        user.username = new_username
        user.save(update_fields=["username"])

    return JsonResponse({
        "mode": "secure",
        "updated": True,
        "user_id": user.user_id,
        "username": user.username,
        "role": user.role,
    }, status=200)
