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
    path("api/security/ssrf-check/", views.api_ssrf_check, name="api_ssrf_check"),
    path("api/security/xxe-check/", views.api_xxe_check, name="api_xxe_check"),
    path("api/security/change-email/", views.api_change_email, name="api_change_email"),
    path("api/security/profile-update/", views.api_profile_update, name="api_profile_update"),
]
