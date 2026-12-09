from django.urls import path

from .views import (
    BrokerAccountDetailView,
    BrokerAccountListView,
    BrokerOAuthCallbackView,
    BrokerProvidersView,
    CreateStatementAccountView,
    DisconnectBrokerAccountView,
    InitiateOAuthConnectView,
    SyncAllBrokersView,
    SyncBrokerAccountView,
    UserBrokerCredentialsView,
)

urlpatterns = [
    path("providers/", BrokerProvidersView.as_view(), name="broker-providers"),
    path("credentials/", UserBrokerCredentialsView.as_view(), name="broker-credentials"),
    path("accounts/", BrokerAccountListView.as_view(), name="broker-accounts"),
    path("accounts/csv/", CreateStatementAccountView.as_view(), name="broker-account-csv"),
    path("accounts/<int:account_id>/sync/", SyncBrokerAccountView.as_view(), name="broker-account-sync"),
    path("accounts/<int:account_id>/disconnect/", DisconnectBrokerAccountView.as_view(), name="broker-account-disconnect"),
    path("accounts/<int:account_id>/", BrokerAccountDetailView.as_view(), name="broker-account-detail"),
    path("connect/", InitiateOAuthConnectView.as_view(), name="broker-oauth-connect"),
    path("sync-all/", SyncAllBrokersView.as_view(), name="broker-sync-all"),
    path("<str:broker_code>/callback/", BrokerOAuthCallbackView.as_view(), name="broker-oauth-callback"),
]
