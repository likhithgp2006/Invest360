from django.urls import path

from .views import (
    AnalyticsView,
    DashboardSummaryView,
    DuplicatesView,
    HistorySnapshotsView,
    HoldingsListView,
    MutualFundsView,
    PnLReportView,
    StatementImportView,
    TimelineView,
    WhatIfSimulatorView,
)

urlpatterns = [
    path("dashboard/", DashboardSummaryView.as_view(), name="portfolio-dashboard"),
    path("holdings/", HoldingsListView.as_view(), name="portfolio-holdings"),
    path("mutual-funds/", MutualFundsView.as_view(), name="portfolio-mutual-funds"),
    path("pnl/", PnLReportView.as_view(), name="portfolio-pnl"),
    path("analytics/", AnalyticsView.as_view(), name="portfolio-analytics"),
    path("duplicates/", DuplicatesView.as_view(), name="portfolio-duplicates"),
    path("timeline/", TimelineView.as_view(), name="portfolio-timeline"),
    path("history/", HistorySnapshotsView.as_view(), name="portfolio-history"),
    path("simulate/", WhatIfSimulatorView.as_view(), name="portfolio-simulate"),
    path("import/", StatementImportView.as_view(), name="portfolio-import"),
]
