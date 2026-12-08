import json

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.brokers.models import BrokerAccount
from .analytics import (
    compute_analytics,
    compute_dashboard_summary,
    compute_duplicates,
    compute_mutual_funds,
    compute_pnl_report,
    run_what_if_simulation,
)
from .importer import import_statement_file
from .models import Holding, PortfolioSnapshot, Transaction
from .serializers import (
    HoldingSerializer,
    PortfolioSnapshotSerializer,
    TransactionSerializer,
)


class DashboardSummaryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        summary = compute_dashboard_summary(request.user)
        analytics = compute_analytics(request.user)
        snapshots = PortfolioSnapshot.objects.filter(user=request.user).order_by("recorded_at")[:60]
        return Response(
            {
                "summary": summary,
                "sector_allocation": analytics.get("sector_allocation", []),
                "broker_allocation": analytics.get("broker_allocation", []),
                "health_score": analytics.get("health_score"),
                "observations": analytics.get("observations", []),
                "snapshots": PortfolioSnapshotSerializer(snapshots, many=True).data,
            }
        )


class HoldingsListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Holding.objects.filter(user=request.user).select_related("broker_account")
        broker_id = request.query_params.get("account_id")
        sector = request.query_params.get("sector")
        if broker_id:
            qs = qs.filter(broker_account_id=broker_id)
        if sector:
            qs = qs.filter(sector__iexact=sector)
        return Response({"holdings": HoldingSerializer(qs, many=True).data})


class MutualFundsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(compute_mutual_funds(request.user))


class PnLReportView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(compute_pnl_report(request.user))


class AnalyticsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(compute_analytics(request.user))


class DuplicatesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(compute_duplicates(request.user))


class TimelineView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Transaction.objects.filter(user=request.user).select_related("broker_account")
        tx_type = request.query_params.get("tx_type")
        source = request.query_params.get("source")
        account_id = request.query_params.get("account_id")
        if tx_type:
            qs = qs.filter(tx_type__iexact=tx_type)
        if source:
            qs = qs.filter(source=source)
        if account_id:
            qs = qs.filter(broker_account_id=account_id)
        return Response(
            {
                "transactions": TransactionSerializer(qs, many=True).data,
                "confirmed_count": qs.filter(is_confirmed=True).count(),
                "inferred_count": qs.filter(is_confirmed=False).count(),
            }
        )


class HistorySnapshotsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = PortfolioSnapshot.objects.filter(user=request.user).order_by("recorded_at")
        return Response({"snapshots": PortfolioSnapshotSerializer(qs, many=True).data})


class WhatIfSimulatorView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        adjustments = request.data.get("adjustments", [])
        if not isinstance(adjustments, list):
            return Response(
                {"detail": "'adjustments' must be a list of {symbol, delta_amount}."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        result = run_what_if_simulation(request.user, adjustments)
        return Response(result)


class StatementImportView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        file_obj = request.FILES.get("file")
        if not file_obj:
            return Response(
                {"detail": "Please upload a CSV or Excel (.xlsx/.xls) file."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        account_id = request.data.get("account_id")
        if not account_id:
            return Response(
                {"detail": "Please select or create a broker account for this statement."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        account = get_object_or_404(BrokerAccount, id=account_id, user=request.user)

        import_mode = (request.data.get("import_mode") or "holdings").strip().lower()
        if import_mode not in ("holdings", "mutual_funds", "transactions"):
            return Response(
                {"detail": "import_mode must be 'holdings', 'mutual_funds', or 'transactions'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        raw_mapping = request.data.get("column_mapping")
        column_mapping = None
        if raw_mapping:
            try:
                column_mapping = json.loads(raw_mapping) if isinstance(raw_mapping, str) else raw_mapping
            except json.JSONDecodeError:
                return Response(
                    {"detail": "Invalid JSON in column_mapping."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        replace_existing = str(request.data.get("replace_existing", "false")).lower() in (
            "1",
            "true",
            "yes",
        )

        try:
            result = import_statement_file(
                user=request.user,
                account=account,
                file_obj=file_obj,
                import_mode=import_mode,
                column_mapping=column_mapping,
                replace_existing=replace_existing,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            return Response(
                {"detail": f"Failed to parse statement file: {exc}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(result, status=status.HTTP_200_OK)
