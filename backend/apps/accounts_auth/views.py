from django.db import connection, transaction
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from .serializers import (
    ChangePasswordSerializer,
    LoginSerializer,
    RegisterSerializer,
    UserProfileSerializer,
)


def _tokens_for_user(user):
    refresh = RefreshToken.for_user(user)
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
    }


class RegisterView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {
                "user": UserProfileSerializer(user).data,
                "tokens": _tokens_for_user(user),
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        return Response(
            {
                "user": UserProfileSerializer(user).data,
                "tokens": _tokens_for_user(user),
            },
            status=status.HTTP_200_OK,
        )


class ThrottledTokenRefreshView(TokenRefreshView):
    throttle_scope = "auth"


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        refresh_token = request.data.get("refresh")
        if refresh_token:
            try:
                token = RefreshToken(refresh_token)
                token.blacklist()
            except Exception:
                pass
        return Response({"detail": "Logged out."}, status=status.HTTP_200_OK)


class ProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserProfileSerializer(request.user).data)

    def patch(self, request):
        serializer = UserProfileSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "auth"

    def post(self, request):
        serializer = ChangePasswordSerializer(
            data=request.data, context={"user": request.user}
        )
        serializer.is_valid(raise_exception=True)
        if not request.user.check_password(serializer.validated_data["current_password"]):
            return Response(
                {"detail": "Current password is incorrect."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        request.user.set_password(serializer.validated_data["new_password"])
        request.user.save(update_fields=["password"])
        return Response({"detail": "Password updated successfully."})


class DeleteAllDataView(APIView):
    """
    Deletes all user investment data (broker tokens/accounts, holdings, transactions,
    snapshots, goals, reports). Optionally deletes the user account itself.
    """

    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request):
        user = request.user
        delete_account = bool(request.data.get("delete_account", False))

        # Revoke/clear all broker credentials and accounts first
        from apps.brokers.models import BrokerAccount
        from apps.goals.models import Goal
        from apps.portfolio.models import (
            Holding,
            PortfolioSnapshot,
            Transaction,
        )
        from apps.reports.models import GeneratedReport

        # Explicitly wipe encrypted tokens before cascading deletion
        BrokerAccount.objects.filter(user=user).update(
            encrypted_access_token="",
            encrypted_refresh_token="",
        )
        Transaction.objects.filter(user=user).delete()
        Holding.objects.filter(user=user).delete()
        PortfolioSnapshot.objects.filter(user=user).delete()
        Goal.objects.filter(user=user).delete()
        GeneratedReport.objects.filter(user=user).delete()
        BrokerAccount.objects.filter(user=user).delete()

        if delete_account:
            user.delete()
            return Response(
                {"detail": "All investment data and your account have been permanently deleted."},
                status=status.HTTP_200_OK,
            )

        return Response(
            {"detail": "All connected accounts, holdings, transactions, snapshots, goals, and reports have been deleted."},
            status=status.HTTP_200_OK,
        )


class HealthCheckView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        db_vendor = connection.vendor
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            db_ok = True
        except Exception:
            db_ok = False
        return Response(
            {
                "status": "ok" if db_ok else "degraded",
                "database": db_vendor,
                "database_connected": db_ok,
            },
            status=status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
        )
