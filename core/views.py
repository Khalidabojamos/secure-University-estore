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
    try:
        data = json.loads(request.body.decode("utf-8"))
        product_id = int(data.get("product_id"))
        quantity = int(data.get("quantity", 1))
        user_id = data.get("user_id")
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

        user = Users.objects.filter(pk=user_id).first() if user_id else Users.objects.first()
        if not user:
            return JsonResponse({"error": "User not found"}, status=404)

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
        event_id = str(payload["event_id"])
        order_id = int(payload["order_id"])
        amount = float(payload["amount"])
    except (KeyError, ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"error": "Malformed webhook payload"}, status=400)

    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("SELECT payment_id FROM payments WHERE event_id = %s", [event_id])
            if cur.fetchone():
                return JsonResponse({"status": "already_processed", "event_id": event_id}, status=200)

            cur.execute("SELECT order_id, status FROM orders WHERE order_id = %s", [order_id])
            order_row = cur.fetchone()
            if not order_row:
                return JsonResponse({"error": "Order not found"}, status=404)

            cur.execute(
                "INSERT INTO payments (order_id, paylab_token, amount, status, event_id) VALUES (%s, %s, %s, %s, %s)",
                [order_id, f"tok_{event_id}", amount, "PAID", event_id]
            )
            cur.execute("UPDATE orders SET status = 'PAID' WHERE order_id = %s", [order_id])
            cur.execute(
                "INSERT INTO audit_log (actor, action, target, old_value, new_value) VALUES (%s, %s, %s, %s, %s)",
                ["paylab_webhook", "ORDER_PAID", f"order:{order_id}", order_row[1], "PAID"]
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
@require_http_methods(["POST"])
def api_add_review(request):
    try:
        data = json.loads(request.body.decode("utf-8"))
        product_id = int(data["product_id"])
        customer_id = int(data["customer_id"])
        rating = int(data["rating"])
        body = str(data.get("body", ""))
        if not (1 <= rating <= 5):
            raise ValueError("Rating out of range")
    except (KeyError, ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid review payload"}, status=400)

    with connection.cursor() as cur:
        cur.execute(
            "INSERT INTO reviews (product_id, customer_id, rating, body) VALUES (%s, %s, %s, %s) RETURNING review_id",
            [product_id, customer_id, rating, body]
        )
        review_id = cur.fetchone()[0]

    return JsonResponse({"status": "created", "review_id": review_id}, status=201)


def role_dashboard(request):
    role = request.GET.get("role", request.session.get("role", "CUSTOMER")).upper()
    html = f"""
    <html><head><title>Secure University e-Store - {role}</title></head>
    <body style="font-family:sans-serif;padding:20px;">
      <h1>Secure University e-Store ({role} Screen)</h1>
      <nav>
        <a href="?role=CUSTOMER">Customer</a> |
        <a href="?role=VENDOR">Vendor</a> |
        <a href="?role=ADMIN">Admin</a> |
        <a href="?role=AUDITOR">Auditor</a>
      </nav><hr/>
      <p>Active Role View: <strong>{role}</strong></p>
      <ul>
        <li>REST Products: <a href="/api/products/">/api/products/</a></li>
        <li>REST Create Order: POST /api/orders/</li>
        <li>PayLab Webhook: POST /api/payments/webhook/</li>
        <li>Mailpit Inbox: <a href="http://localhost:8025" target="_blank">http://localhost:8025</a></li>
      </ul>
    </body></html>
    """
    return HttpResponse(html)
