from rest_framework import serializers
from .serializers_report_chart import ReportChartSpecSerializer


class ReportCatalogItemSerializer(serializers.Serializer):
    key = serializers.CharField()
    title = serializers.CharField()
    fields = serializers.ListField(child=serializers.CharField())
    exportable = serializers.BooleanField()
    export_estimate = serializers.BooleanField(required=False)
    summary = serializers.BooleanField()
    required_modules = serializers.ListField(child=serializers.CharField())
    available = serializers.BooleanField(allow_null=True)
    unavailable_reason = serializers.CharField(allow_null=True)
    grains = serializers.ListField(child=serializers.CharField())
    chart_hint = serializers.CharField()
    chart_spec = ReportChartSpecSerializer(allow_null=True)
    identity_bearing = serializers.BooleanField()
    aggregate_supported = serializers.BooleanField()
    allowed_formats = serializers.ListField(child=serializers.ChoiceField(choices=["csv", "xlsx", "pdf"]))
    schedulable = serializers.BooleanField()
    previewable = serializers.BooleanField()
    condition_metrics = serializers.ListField(child=serializers.CharField())
    group = serializers.CharField(required=False, help_text="Module group key the report reads under (or `platform`).")
    group_label = serializers.CharField(required=False)
    group_order = serializers.IntegerField(required=False, help_text="Position of the group in the module-switch order.")


class ReportCatalogSerializer(serializers.Serializer):
    results = ReportCatalogItemSerializer(many=True)


class GenericAnalyticsReportSerializer(serializers.Serializer):
    report_key = serializers.CharField(required=False)
    rows = serializers.ListField(child=serializers.ListField(child=serializers.JSONField()))
    typed_rows = serializers.ListField(child=serializers.DictField(), required=False)
    meta = serializers.DictField(required=False)


class PlatformAnalyticsReportSerializer(GenericAnalyticsReportSerializer):
    chart_spec = ReportChartSpecSerializer(help_text="Canonical chart fields, units, and partitions from the report definition.")
