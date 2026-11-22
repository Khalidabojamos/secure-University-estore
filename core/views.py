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