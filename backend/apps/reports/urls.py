from django.urls import path

from .views import GenerateReportView, ReportListView

urlpatterns = [
    path("", ReportListView.as_view(), name="reports-list"),
    path("generate/", GenerateReportView.as_view(), name="reports-generate"),
]
