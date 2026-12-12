from django.urls import path

from .views import (
    LabQuoteView,
    LabSymbolsView,
    PaperOrderCancelView,
    PaperOrderJournalView,
    PaperOrderPlaceView,
    PaperReplayView,
    PaperResetView,
    PaperStateView,
    PaperWatchlistView,
    StrategyBacktestView,
    StrategyRunListView,
)

urlpatterns = [
    path("symbols/", LabSymbolsView.as_view(), name="lab-symbols"),
    path("quotes/", LabQuoteView.as_view(), name="lab-quotes"),
    path("paper/state/", PaperStateView.as_view(), name="lab-paper-state"),
    path("paper/orders/", PaperOrderPlaceView.as_view(), name="lab-paper-orders"),
    path("paper/orders/<int:order_id>/cancel/", PaperOrderCancelView.as_view(), name="lab-paper-order-cancel"),
    path("paper/orders/<int:order_id>/journal/", PaperOrderJournalView.as_view(), name="lab-paper-order-journal"),
    path("paper/replay/", PaperReplayView.as_view(), name="lab-paper-replay"),
    path("paper/reset/", PaperResetView.as_view(), name="lab-paper-reset"),
    path("paper/watchlist/", PaperWatchlistView.as_view(), name="lab-paper-watchlist"),
    path("backtest/", StrategyBacktestView.as_view(), name="lab-backtest"),
    path("runs/", StrategyRunListView.as_view(), name="lab-runs"),
    path("runs/<int:run_id>/", StrategyRunListView.as_view(), name="lab-run-detail"),
]
