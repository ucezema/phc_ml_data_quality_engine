"""
XtraVal — Validation App Models (5 indicators)
File: apps/validation/models.py

Indicators: BCG, Penta3, ANC1, ANC4, Deliveries
"""

from django.db import models
from apps.capture.models import FacilityCrosswalk


class MonthlyFacilitySummary(models.Model):
    """
    One row = one facility's data for one month from one source.

    Four rows per facility per month (when all sources have data):
        source=register_extract  — from LLM-extracted register photos
        source=msf_extract       — from LLM-extracted MSF photos
        source=ephc              — from ePHC weekly reports (SQL view)
        source=dhis2             — from DHIS2 API
    """

    SOURCE_CHOICES = [
        ("register_extract", "Register Extract"),
        ("msf_extract", "MSF Extract"),
        ("ephc", "ePHC Weekly Reports"),
        ("dhis2", "DHIS2 Monthly"),
    ]

    # ── Identity ────────────────────────────────────────────────
    facility = models.ForeignKey(
        FacilityCrosswalk,
        on_delete=models.CASCADE,
        related_name="monthly_summaries",
    )
    month = models.DateField(help_text="First day of month, e.g., 2026-01-01")
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES)

    # ── The 5 indicators ────────────────────────────────────────
    bcg = models.IntegerField(null=True, blank=True, help_text="BCG doses given")
    penta3 = models.IntegerField(null=True, blank=True, help_text="Penta3 doses given")
    anc1 = models.IntegerField(null=True, blank=True, help_text="ANC 1st visits")
    anc4 = models.IntegerField(null=True, blank=True, help_text="ANC 4th visits")
    deliveries = models.IntegerField(null=True, blank=True, help_text="Total deliveries")

    # ── Metadata ────────────────────────────────────────────────
    weeks_reported = models.IntegerField(
        null=True, blank=True,
        help_text="Weeks contributing (ePHC source only)"
    )
    pull_date = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "validation_monthlyfacilitysummary"
        unique_together = ["facility", "month", "source"]
        ordering = ["-month", "facility"]
        verbose_name = "Monthly Facility Summary"
        verbose_name_plural = "Monthly Facility Summaries"

    def __str__(self):
        m = self.month.strftime("%Y-%m") if self.month else "?"
        return f"{self.facility.ephc_name} — {m} — {self.get_source_display()}"


class AnomalyAlert(models.Model):
    """Flagged data quality anomalies with SHAP explanations."""

    SEVERITY_CHOICES = [("high", "High"), ("medium", "Medium"), ("low", "Low")]
    STATUS_CHOICES = [
        ("open", "Open"), ("reviewed", "Reviewed"),
        ("resolved", "Resolved"), ("false_positive", "False Positive"),
    ]

    facility = models.ForeignKey(
        FacilityCrosswalk, on_delete=models.CASCADE, related_name="anomaly_alerts",
    )
    month = models.DateField()
    severity = models.CharField(max_length=10, choices=SEVERITY_CHOICES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="open")
    anomaly_type = models.CharField(max_length=50)
    description = models.TextField()
    transition_point = models.CharField(max_length=30, blank=True, default="")
    model_name = models.CharField(max_length=50, blank=True, default="")
    anomaly_score = models.FloatField(null=True, blank=True)
    shap_explanation = models.JSONField(null=True, blank=True)
    feature_values = models.JSONField(null=True, blank=True)
    reviewed_by = models.CharField(max_length=100, blank=True, default="")
    review_notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "validation_anomalyalert"
        ordering = ["-created_at"]
        verbose_name = "Anomaly Alert"
        verbose_name_plural = "Anomaly Alerts"

    def __str__(self):
        m = self.month.strftime("%Y-%m") if self.month else "?"
        return f"{self.facility.ephc_name} — {m} — {self.severity} — {self.anomaly_type}"
