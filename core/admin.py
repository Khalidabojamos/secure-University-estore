from django.contrib import admin
from .models import Users, Products, Orders

admin.site.register(Users)
admin.site.register(Products)
admin.site.register(Orders)