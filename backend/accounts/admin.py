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
    exclude = ["password"]


@admin.register(Invitation)
class InvitationAdmin(admin.ModelAdmin):
    list_display = ["email", "company", "role", "expires_at", "accepted_at"]
