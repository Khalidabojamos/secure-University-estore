from django.urls import path
from . import views

urlpatterns = [
    path("", views.role_dashboard, name="role_dashboard"),
    path("api/products/", views.products_list, name="api_products_list"),
    path("api/orders/", views.create_order, name="api_create_order"),
    path("api/reviews/", views.api_add_review, name="api_add_review"),
    path("api/payments/webhook/", views.paylab_webhook, name="paylab_webhook"),
    path("api/auth/login/", views.api_login, name="api_login"),
    path("api/auth/password-reset/", views.api_password_reset, name="api_password_reset"),
]
