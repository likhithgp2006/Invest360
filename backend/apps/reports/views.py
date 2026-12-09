from django.http import HttpResponse
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts_auth.mixins import UserScopedMixin
from .generators import REPORT_TITLES, build_excel_report, build_pdf_report
from .models import GeneratedReport


class GeneratedReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = GeneratedReport
        fields = ["id", "report_type", "file_format", "title", "rows_count", "created_at"]


class ReportListView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        reports = self.get_user_queryset(GeneratedReport)[:30]
        return Response({"reports": GeneratedReportSerializer(reports, many=True).data})


class GenerateReportView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        report_type = (request.data.get("report_type") or "complete").strip()
        file_format = (request.data.get("file_format") or "pdf").strip().lower()

        if report_type not in REPORT_TITLES:
            return Response(
                {"detail": f"Unsupported report_type '{report_type}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if file_format not in ("pdf", "xlsx"):
            return Response(
                {"detail": "file_format must be 'pdf' or 'xlsx'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if file_format == "pdf":
            content, rows_count = build_pdf_report(request.user, report_type)
            content_type = "application/pdf"
            ext = "pdf"
        else:
            content, rows_count = build_excel_report(request.user, report_type)
            content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ext = "xlsx"

        GeneratedReport.objects.create(
            user=request.user,
            report_type=report_type,
            file_format=file_format,
            title=REPORT_TITLES[report_type],
            rows_count=rows_count,
        )

        filename = f"invest360_{report_type}.{ext}"
        response = HttpResponse(content, content_type=content_type)
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response
