from django.urls import path
from . import views

urlpatterns = [
    path("api/products/", views.products_list, name="api_products_list"),
    path("api/orders/", views.create_order, name="api_create_order"),
]