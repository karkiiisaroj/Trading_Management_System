from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path

from market.scraper.pipeline import run_import
from market.scraper.sources import UploadedCsvSource

from .models import ImportRun, BrokerSecurityAssignment, Company, MarketData, Security


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ("name", "registration_number", "sector", "is_active", "created_at")
    search_fields = ("name", "registration_number", "sector")
    list_filter = ("is_active", "sector")


@admin.register(Security)
class SecurityAdmin(admin.ModelAdmin):
    list_display = ("symbol", "name", "company", "security_type", "isin", "is_active")
    search_fields = ("symbol", "name", "isin", "company__name")
    list_filter = ("security_type", "is_active")
    autocomplete_fields = ("company",)


@admin.register(MarketData)
class MarketDataAdmin(admin.ModelAdmin):
    list_display = (
        "security", "trading_date", "open_price", "high_price",
        "low_price", "close_price", "volume", "turnover",
    )
    search_fields = ("security__symbol",)
    list_filter = ("trading_date",)
    date_hierarchy = "trading_date"
    autocomplete_fields = ("security",)


@admin.register(BrokerSecurityAssignment)
class BrokerSecurityAssignmentAdmin(admin.ModelAdmin):
    list_display = ("broker", "security", "is_active", "assigned_at")
    search_fields = ("broker__broker_code", "security__symbol")
    list_filter = ("is_active",)
    autocomplete_fields = ("broker", "security")


class UploadForm(forms.Form):
    file = forms.FileField(
        label="CSV file",
        help_text="Columns: symbol, date, open, high, low, close, volume (turnover optional).",
    )


@admin.register(ImportRun)
class ImportRunAdmin(admin.ModelAdmin):
    change_list_template = "admin/market/importrun/change_list.html"
    list_display = ("started_at", "source", "status", "inserted", "updated", "skipped")
    list_filter = ("status",)
    readonly_fields = [f.name for f in ImportRun._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        custom = [
            path(
                "upload/",
                self.admin_site.admin_view(self.upload_view),
                name="market_importrun_upload",
            )
        ]
        return custom + super().get_urls()

    def upload_view(self, request):
        """Administrators import market data from a CSV they upload."""
        if not request.user.has_perm("market.add_marketdata"):
            raise PermissionDenied
        form = UploadForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            report = run_import(UploadedCsvSource(form.cleaned_data["file"]))
            level = messages.ERROR if report.status == "FAILED" else messages.SUCCESS
            self.message_user(
                request,
                f"{report.status}: {report.inserted} added, {report.updated} updated, "
                f"{report.unchanged} unchanged, {report.skipped} skipped. "
                + " | ".join(report.errors[:5]),
                level=level,
            )
            return redirect("admin:market_importrun_changelist")
        context = {**self.admin_site.each_context(request), "form": form,
                   "title": "Import market data from CSV", "opts": self.model._meta}
        return TemplateResponse(request, "admin/market/importrun/upload.html", context)
