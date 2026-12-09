from datetime import timedelta
import secrets
from urllib.parse import urlencode

from django.conf import settings
from django.shortcuts import redirect
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts_auth.mixins import UserScopedMixin
from apps.portfolio.models import Holding, Transaction
from apps.portfolio.snapshots import create_portfolio_snapshot
from .adapters import (
    ADAPTER_REGISTRY,
    BrokerAPIError,
    BrokerConfigError,
    get_adapter_for_user,
)
from .models import BrokerAccount, UserBrokerCredential
from .serializers import BrokerAccountSerializer, CreateStatementAccountSerializer
from .sync_service import sync_all_user_accounts, sync_broker_account

BROKER_DISPLAY_NAMES = {
    "zerodha": "Zerodha Kite",
    "upstox": "Upstox",
    "groww": "Groww",
    "cas_upload": "CAS / MF Statement",
    "other": "Other Broker",
}


class BrokerProvidersView(UserScopedMixin, APIView):
    """Lists supported OAuth broker integrations and their configuration status for THIS user."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        user_creds = {
            c.broker_code: c
            for c in self.get_user_queryset(UserBrokerCredential)
        }
        providers = []
        for code in ADAPTER_REGISTRY:
            adapter, used_byok = get_adapter_for_user(code, request.user)
            providers.append(
                {
                    "broker_code": code,
                    "broker_name": adapter.broker_name,
                    "oauth_configured": adapter.is_configured(),
                    "has_own_key": code in user_creds,
                    "mode": "byok" if used_byok else ("platform" if adapter.is_configured() else "unconfigured"),
                    "access_scope": "Read-only (Profile, Holdings, Positions, Trades)",
                }
            )
        return Response({"providers": providers})


class UserBrokerCredentialsView(UserScopedMixin, APIView):
    """
    Bring-Your-Own-Key (BYOK) management: stores a user's own encrypted broker API key/secret.
    Never returns plaintext secrets or full keys to the browser.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        creds = self.get_user_queryset(UserBrokerCredential)
        data = {
            c.broker_code: {
                "configured": True,
                "masked_key": c.masked_key(),
                "updated_at": c.updated_at.isoformat(),
            }
            for c in creds
        }
        return Response({"credentials": data})

    def post(self, request):
        broker_code = (request.data.get("broker_code") or "").strip().lower()
        api_key = (request.data.get("api_key") or "").strip()
        api_secret = (request.data.get("api_secret") or "").strip()

        if broker_code not in ADAPTER_REGISTRY:
            return Response(
                {"detail": "Unsupported broker_code."}, status=status.HTTP_400_BAD_REQUEST
            )
        if not api_key or not api_secret:
            return Response(
                {"detail": "Both API Key and API Secret are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        cred, _ = UserBrokerCredential.objects.get_or_create(
            user=request.user, broker_code=broker_code
        )
        cred.set_api_key(api_key)
        cred.set_api_secret(api_secret)
        cred.save()
        return Response(
            {
                "broker_code": broker_code,
                "configured": True,
                "masked_key": cred.masked_key(),
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request):
        broker_code = (request.query_params.get("broker_code") or request.data.get("broker_code") or "").strip().lower()
        deleted, _ = self.get_user_queryset(UserBrokerCredential).filter(
            broker_code=broker_code
        ).delete()
        return Response({"deleted": bool(deleted)})


class BrokerAccountListView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        accounts = self.get_user_queryset(BrokerAccount).prefetch_related("holdings")
        return Response({"accounts": BrokerAccountSerializer(accounts, many=True).data})


class CreateStatementAccountView(UserScopedMixin, APIView):
    """Creates a statement-only or CAS account for the authenticated user."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CreateStatementAccountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        code = serializer.validated_data["broker_code"]
        conn_type = serializer.validated_data.get("connection_type") or (
            "cas_upload" if code == "cas_upload" else "csv_only"
        )
        custom_name = (serializer.validated_data.get("broker_name") or "").strip()
        broker_name = custom_name or BROKER_DISPLAY_NAMES.get(code, "Other Broker")
        label = (serializer.validated_data.get("account_label") or "").strip() or f"{broker_name} (Statement)"

        account = BrokerAccount.objects.create(
            user=request.user,
            broker_code=code,
            broker_name=broker_name,
            account_label=label,
            connection_type=conn_type,
            status="csv_only",
            consent_given_at=timezone.now(),
        )
        return Response(
            {"account": BrokerAccountSerializer(account).data},
            status=status.HTTP_201_CREATED,
        )


class InitiateOAuthConnectView(UserScopedMixin, APIView):
    """
    Starts per-user read-only OAuth flow for Zerodha, Upstox, or Groww.
    Generates a 10-minute one-time state bound strictly to request.user.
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
            adapter, used_byok = get_adapter_for_user(broker_code, request.user)
            state = secrets.token_urlsafe(32)
            auth_url = adapter.connect(state=state)
        except BrokerConfigError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        expires_at = timezone.now() + timedelta(minutes=10)

        if reconnect_id:
            account = self.get_user_object_or_404(
                BrokerAccount, id=reconnect_id, broker_code=broker_code
            )
            account.oauth_state = state
            account.oauth_state_expires_at = expires_at
            account.consent_given_at = timezone.now()
            account.last_sync_error = ""
            account.used_byok = used_byok
            if account_label:
                account.account_label = account_label
            account.save(
                update_fields=[
                    "oauth_state",
                    "oauth_state_expires_at",
                    "consent_given_at",
                    "last_sync_error",
                    "used_byok",
                    "account_label",
                    "updated_at",
                ]
            )
        else:
            account = BrokerAccount.objects.create(
                user=request.user,
                broker_code=broker_code,
                broker_name=adapter.broker_name,
                account_label=account_label or adapter.broker_name,
                connection_type="oauth",
                status="pending",
                used_byok=used_byok,
                oauth_state=state,
                oauth_state_expires_at=expires_at,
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
    Verifies non-expired one-time state, blocks cross-user duplicate broker accounts,
    encrypts the token for THAT user only, syncs holdings, and redirects back.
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
        ).select_related("user").first()
        if not account or not account.is_oauth_state_valid(state):
            if account:
                account.oauth_state = ""
                account.oauth_state_expires_at = None
                account.save(update_fields=["oauth_state", "oauth_state_expires_at", "updated_at"])
            return self._error_redirect("Invalid or expired OAuth session state.")

        if request.query_params.get("error"):
            err_msg = request.query_params.get("error_description") or request.query_params.get("error")
            account.status = "sync_failed"
            account.last_sync_error = str(err_msg)
            account.oauth_state = ""
            account.oauth_state_expires_at = None
            account.save(update_fields=["status", "last_sync_error", "oauth_state", "oauth_state_expires_at", "updated_at"])
            return self._error_redirect(str(err_msg))

        try:
            adapter, used_byok = get_adapter_for_user(broker_code, account.user)
            token_result = adapter.exchange_token(dict(request.query_params.items()))
            profile = adapter.fetch_profile(token_result.access_token)
            broker_uid = (profile.broker_user_id or token_result.broker_user_id or "").strip()

            # Block connecting the same broker account to a different Invest360 user
            if broker_uid and BrokerAccount.objects.filter(
                broker_code=broker_code, broker_user_id=broker_uid
            ).exclude(user=account.user).exclude(status="disconnected").exists():
                account.clear_tokens()
                account.status = "disconnected"
                account.last_sync_error = "This broker account is already connected to another Invest360 user."
                account.save()
                return self._error_redirect(account.last_sync_error)

            account.set_access_token(token_result.access_token)
            if token_result.refresh_token:
                account.set_refresh_token(token_result.refresh_token)
            account.token_expires_at = token_result.expires_at
            account.oauth_state = ""
            account.oauth_state_expires_at = None
            account.used_byok = used_byok
            account.broker_user_id = broker_uid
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
            account.oauth_state_expires_at = None
            account.save(update_fields=["status", "last_sync_error", "oauth_state", "oauth_state_expires_at", "updated_at"])
            return self._error_redirect(str(exc))

        qs = urlencode({"oauth": "success", "account_id": account.id})
        return redirect(f"{settings.FRONTEND_BASE_URL}/pages/accounts.html?{qs}")


class SyncBrokerAccountView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "broker_sync"

    def post(self, request, account_id: int):
        account = self.get_user_object_or_404(BrokerAccount, id=account_id)
        result = sync_broker_account(account)
        return Response(
            {
                "result": result,
                "account": BrokerAccountSerializer(account).data,
            },
            status=status.HTTP_200_OK,
        )


class SyncAllBrokersView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "broker_sync"

    def post(self, request):
        results = sync_all_user_accounts(request.user)
        accounts = self.get_user_queryset(BrokerAccount).prefetch_related("holdings")
        return Response(
            {
                "results": results,
                "accounts": BrokerAccountSerializer(accounts, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


class DisconnectBrokerAccountView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, account_id: int):
        account = self.get_user_object_or_404(BrokerAccount, id=account_id)
        delete_data = bool(request.data.get("delete_data", False))

        if account.connection_type == "oauth":
            token = account.get_access_token()
            if token:
                try:
                    adapter, _ = get_adapter_for_user(account.broker_code, request.user)
                    adapter.disconnect(token)
                except BrokerAPIError:
                    pass
        account.clear_tokens()
        account.status = "disconnected"
        account.last_sync_error = ""
        account.save()

        if delete_data:
            Transaction.objects.filter(user=request.user, broker_account=account).delete()
            Holding.objects.filter(user=request.user, broker_account=account).delete()
            create_portfolio_snapshot(request.user)

        return Response({"account": BrokerAccountSerializer(account).data})


class BrokerAccountDetailView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, account_id: int):
        account = self.get_user_object_or_404(BrokerAccount, id=account_id)
        if account.connection_type == "oauth":
            token = account.get_access_token()
            if token:
                try:
                    adapter, _ = get_adapter_for_user(account.broker_code, request.user)
                    adapter.disconnect(token)
                except BrokerAPIError:
                    pass
        account.clear_tokens()
        account.delete()
        create_portfolio_snapshot(request.user)
        return Response({"detail": "Account removed."}, status=status.HTTP_200_OK)
