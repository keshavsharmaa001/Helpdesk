from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ["username", "email", "role", "is_staff"]
    list_filter = ["role", "is_staff", "is_active"]
    # UserAdmin doesn't know about our extra field, so add it to both forms.
    fieldsets = UserAdmin.fieldsets + (("Ticket system", {"fields": ["role"]}),)
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Ticket system", {"fields": ["email", "role"]}),
    )
