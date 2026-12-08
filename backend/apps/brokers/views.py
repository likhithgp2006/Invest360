import secrets
from urllib.parse import urlencode

from django.conf import settings
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.portfolio.snapshots import create_portfolio_snapshot
from .adapters import (
    ADAPTER_REGISTRY,
    BrokerAPIError,
    BrokerConfigError,
    get_adapter,
)
from .models import BrokerAccount
from .serializers import BrokerAccountSerializer, CreateStatementAccountSerializer
from .sync_service import sync_all_user_accounts, sync_broker_account

BROKER_DISPLAY_NAMES = {
    "zerodha": "Zerodha Kite",
    "upstox": "Upstox",
    "groww": "Groww",
    "other": "Other Broker",
}


class BrokerProvidersView(APIView):
    """Lists supported OAuth broker integrations and their configuration status (no secrets exposed)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        providers = []
        for code, adapter_cls in ADAPTER_REGISTRY.items():
            adapter = adapter_cls()
            providers.append(
                {
                    "broker_code": code,
                    "broker_name": adapter.broker_name,
                    "oauth_configured": adapter.is_configured(),
                    "access_scope": "Read-only (Profile, Holdings, Positions, Trades)",
                }
            )
        return Response({"providers": providers})


class BrokerAccountListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        accounts = BrokerAccount.objects.filter(user=request.user).prefetch_related("holdings")
        return Response({"accounts": BrokerAccountSerializer(accounts, many=True).data})


class CreateStatementAccountView(APIView):
    """Creates a statement-only account for users importing CSV/Excel broker statements."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CreateStatementAccountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        code = serializer.validated_data["broker_code"]
        custom_name = (serializer.validated_data.get("broker_name") or "").strip()
        broker_name = custom_name or BROKER_DISPLAY_NAMES.get(code, "Other Broker")
        label = (serializer.validated_data.get("account_label") or "").strip() or f"{broker_name} (CSV)"

        account = BrokerAccount.objects.create(
            user=request.user,
            broker_code=code,
            broker_name=broker_name,
            account_label=label,
            connection_type="csv_only",
            status="csv_only",
            consent_given_at=timezone.now(),
        )
        return Response(
            {"account": BrokerAccountSerializer(account).data},
            status=status.HTTP_201_CREATED,
        )


class InitiateOAuthConnectView(APIView):
    """
    Starts read-only OAuth flow for Zerodha, Upstox, or Groww.
    Requires explicit user consent. Never collects broker passwords/PINs/TOTP.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        broker_code = (request.data.get("broker_code") or "").strip().lower()
        consent_accepted = bool(request.data.get("consent_accepted", False))
        account_label = (request.data.get("account_label") or "").strip()
        reconnect_id = request.data.get("account_id")

        if not consent_accepted:
            return Response(
                {"detail": "Please review and accept the read-only access consent before connecting."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            adapter = get_adapter(broker_code)
        except BrokerConfigError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        state = secrets.token_urlsafe(32)
        try:
            auth_url = adapter.connect(state=state)
        except BrokerConfigError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        if reconnect_id:
            account = get_object_or_404(
                BrokerAccount, id=reconnect_id, user=request.user, broker_code=broker_code
            )
            account.oauth_state = state
            account.consent_given_at = timezone.now()
            account.last_sync_error = ""
            if account_label:
                account.account_label = account_label
            account.save(update_fields=["oauth_state", "consent_given_at", "last_sync_error", "account_label", "updated_at"])
        else:
            account = BrokerAccount.objects.create(
                user=request.user,
                broker_code=broker_code,
                broker_name=adapter.broker_name,
                account_label=account_label or adapter.broker_name,
                connection_type="oauth",
                status="pending",
                oauth_state=state,
                consent_given_at=timezone.now(),
            )

        return Response(
            {
                "account_id": account.id,
                "broker_code": broker_code,
                "auth_url": auth_url,
            },
            status=status.HTTP_200_OK,
        )


class BrokerOAuthCallbackView(APIView):
    """
    OAuth redirect callback invoked by the broker after user login.
    Exchanges request_token/code for an access token, encrypts at rest, syncs holdings,
    and redirects back to the Accounts page.
    """

    permission_classes = [AllowAny]

    def _error_redirect(self, reason: str):
        qs = urlencode({"oauth": "error", "reason": reason[:200]})
        return redirect(f"{settings.FRONTEND_BASE_URL}/pages/accounts.html?{qs}")

    def get(self, request, broker_code: str):
        state = (request.query_params.get("state") or "").strip()
        if not state:
            return self._error_redirect("Missing OAuth state parameter.")

        account = BrokerAccount.objects.filter(
            broker_code=broker_code, oauth_state=state
        ).first()
        if not account:
            return self._error_redirect("Invalid or expired OAuth session state.")

        if request.query_params.get("error"):
            err_msg = request.query_params.get("error_description") or request.query_params.get("error")
            account.status = "sync_failed"
            account.last_sync_error = str(err_msg)
            account.oauth_state = ""
            account.save(update_fields=["status", "last_sync_error", "oauth_state", "updated_at"])
            return self._error_redirect(str(err_msg))

        try:
            adapter = get_adapter(broker_code)
            token_result = adapter.exchange_token(dict(request.query_params.items()))
            account.set_access_token(token_result.access_token)
            if token_result.refresh_token:
                account.set_refresh_token(token_result.refresh_token)
            account.token_expires_at = token_result.expires_at
            account.oauth_state = ""

            profile = adapter.fetch_profile(token_result.access_token)
            account.broker_user_id = profile.broker_user_id or token_result.broker_user_id
            if not account.account_label or account.account_label == adapter.broker_name:
                if profile.user_name:
                    account.account_label = f"{adapter.broker_name} ({profile.user_name})"
            account.status = "connected"
            account.last_sync_error = ""
            account.save()

            sync_broker_account(account)
        except BrokerAPIError as exc:
            account.status = "sync_failed"
            account.last_sync_error = str(exc)
            account.oauth_state = ""
            account.save(update_fields=["status", "last_sync_error", "oauth_state", "updated_at"])
            return self._error_redirect(str(exc))

        qs = urlencode({"oauth": "success", "account_id": account.id})
        return redirect(f"{settings.FRONTEND_BASE_URL}/pages/accounts.html?{qs}")


class SyncBrokerAccountView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "broker_sync"

    def post(self, request, account_id: int):
        account = get_object_or_404(BrokerAccount, id=account_id, user=request.user)
        result = sync_broker_account(account)
        return Response(
            {
                "result": result,
                "account": BrokerAccountSerializer(account).data,
            },
            status=status.HTTP_200_OK,
        )


class SyncAllBrokersView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "broker_sync"

    def post(self, request):
        results = sync_all_user_accounts(request.user)
        accounts = BrokerAccount.objects.filter(user=request.user).prefetch_related("holdings")
        return Response(
            {
                "results": results,
                "accounts": BrokerAccountSerializer(accounts, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


class DisconnectBrokerAccountView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, account_id: int):
        account = get_object_or_404(BrokerAccount, id=account_id, user=request.user)
        if account.connection_type == "oauth":
            token = account.get_access_token()
            if token:
                try:
                    adapter = get_adapter(account.broker_code)
                    adapter.disconnect(token)
                except BrokerAPIError:
                    pass
        account.clear_tokens()
        account.status = "disconnected"
        account.last_sync_error = ""
        account.save()
        return Response({"account": BrokerAccountSerializer(account).data})


class BrokerAccountDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, account_id: int):
        account = get_object_or_404(BrokerAccount, id=account_id, user=request.user)
        if account.connection_type == "oauth":
            token = account.get_access_token()
            if token:
                try:
                    get_adapter(account.broker_code).disconnect(token)
                except BrokerAPIError:
                    pass
        account.clear_tokens()
        account.delete()
        create_portfolio_snapshot(request.user)
        return Response({"detail": "Account removed."}, status=status.HTTP_200_OK)
