from django.urls import path

from .views import (
    ChangePasswordView,
    DeleteAllDataView,
    HealthCheckView,
    LoginView,
    LogoutView,
    ProfileView,
    RegisterView,
    ThrottledTokenRefreshView,
)

urlpatterns = [
    path("register/", RegisterView.as_view(), name="auth-register"),
    path("login/", LoginView.as_view(), name="auth-login"),
    path("refresh/", ThrottledTokenRefreshView.as_view(), name="auth-refresh"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("profile/", ProfileView.as_view(), name="auth-profile"),
    path("change-password/", ChangePasswordView.as_view(), name="auth-change-password"),
    path("delete-all-data/", DeleteAllDataView.as_view(), name="auth-delete-all-data"),
    path("health/", HealthCheckView.as_view(), name="health-check"),
]
