from django.contrib import admin
from .models import MonthlyFacilitySummary, AnomalyAlert


@admin.register(MonthlyFacilitySummary)
class MonthlyFacilitySummaryAdmin(admin.ModelAdmin):
    list_display = [
        "facility",
        "month",
        "source",
        "bcg",
        "penta3",
        "anc1",
        "anc4",
        "deliveries",
    ]
    list_filter = ["source", "month"]
    search_fields = ["facility__ephc_name"]


@admin.register(AnomalyAlert)
class AnomalyAlertAdmin(admin.ModelAdmin):
    list_display = ["facility", "month", "severity", "anomaly_type", "status"]
    list_filter = ["severity", "status", "month"]
    search_fields = ["facility__ephc_name"]
