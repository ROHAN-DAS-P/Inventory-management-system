"""Django admin pages for accounts (at /admin/, for developers only)."""

from django.contrib import admin

from .models import Company, Invitation, User


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ["name", "slug", "allow_negative_stock", "created_at"]


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ["email", "company", "role", "is_active"]
    list_filter = ["role", "is_active", "company"]
    search_fields = ["email"]
    # Never show the password hash in the admin form.
    exclude = ["password"]


@admin.register(Invitation)
class InvitationAdmin(admin.ModelAdmin):
    list_display = ["email", "company", "role", "expires_at", "accepted_at"]
