from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Broker, BrokerInvestorAssignment, Investor, User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("Role", {"fields": ("role",)}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("Role", {"fields": ("role",)}),)
    list_display = ("username", "email", "role", "is_active", "is_staff")
    list_filter = ("role", "is_active", "is_staff")


@admin.register(Investor)
class InvestorAdmin(admin.ModelAdmin):
    list_display = ("client_id", "user", "phone", "is_active", "created_at")
    search_fields = ("client_id", "user__username", "phone")
    list_filter = ("is_active",)


@admin.register(Broker)
class BrokerAdmin(admin.ModelAdmin):
    list_display = ("broker_code", "name", "user", "is_active", "created_at")
    search_fields = ("broker_code", "name", "user__username")
    list_filter = ("is_active",)


@admin.register(BrokerInvestorAssignment)
class BrokerInvestorAssignmentAdmin(admin.ModelAdmin):
    list_display = ("broker", "investor", "is_active", "assigned_at")
    list_filter = ("is_active",)
    search_fields = ("broker__broker_code", "investor__client_id")
