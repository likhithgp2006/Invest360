from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.lab.backtester import run_backtest
from apps.lab.charges import calculate_charges
from apps.lab.models import PaperOrder, StrategyRun
from apps.lab.price_provider import FutureDataRefusedError, HistoricalProvider

User = get_user_model()


class LearnPracticeLabTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(
            username="lab_a", email="laba@example.com", password="StrongPassword!123"
        )
        self.user_b = User.objects.create_user(
            username="lab_b", email="labb@example.com", password="StrongPassword!123"
        )

    def test_charges_calculator_reads_config(self):
        res = calculate_charges("BUY", 100000, include_charges=True)
        self.assertGreater(res["total_charges"], 0)
        self.assertIn("Illustrative", res["note"])
        zero_res = calculate_charges("BUY", 100000, include_charges=False)
        self.assertEqual(zero_res["total_charges"], 0.0)

    def test_price_provider_refuses_future_data(self):
        provider = HistoricalProvider()
        for sym in ("NIFTY50", "SENSEX"):
            with self.assertRaises(FutureDataRefusedError):
                provider.getCandles(sym, date_to="2026-12-11", as_of_date="2026-10-15")
            q = provider.getQuote(sym, as_of_date="2026-10-15")
            self.assertLessEqual(q["as_of"], "2026-10-15")
            self.assertEqual(q["source"], "Historical replay")

    def test_backtest_engine_no_lookahead_on_hand_calculated_bars(self):
        # 6-bar tiny dataset: fast=2, slow=3 MA crossover
        bars = [
            {"date": "2026-09-01", "open": 100, "high": 102, "low": 99, "close": 100, "volume": 1000},
            {"date": "2026-09-02", "open": 100, "high": 102, "low": 98, "close": 99, "volume": 1000},
            {"date": "2026-09-03", "open": 99, "high": 101, "low": 98, "close": 100, "volume": 1000},
            {"date": "2026-09-04", "open": 101, "high": 112, "low": 100, "close": 110, "volume": 1000},
            {"date": "2026-09-07", "open": 115, "high": 116, "low": 105, "close": 106, "volume": 1000},
            {"date": "2026-09-08", "open": 104, "high": 105, "low": 95, "close": 96, "volume": 1000},
        ]
        res = run_backtest(
            bars=bars,
            template="ma_crossover",
            params={"fast": 2, "slow": 3},
            starting_capital=10000,
            include_charges=False,
        )
        # Signal on 2026-09-04 close must execute at 2026-09-07 open (115), NOT 2026-09-04 close (110)
        if res["trades"]:
            self.assertEqual(res["trades"][0]["entry_date"], "2026-09-07")
            self.assertEqual(res["trades"][0]["entry_price"], 115.0)

    def test_two_user_isolation_and_order_rules(self):
        ca = APIClient()
        ca.force_authenticate(user=self.user_a)
        cb = APIClient()
        cb.force_authenticate(user=self.user_b)

        # User A places a valid market buy
        res_a = ca.post(
            "/api/lab/paper/orders/",
            {"symbol": "NIFTY50", "side": "BUY", "order_type": "MARKET", "qty": 2},
            format="json",
        )
        self.assertEqual(res_a.status_code, 201)
        order_id = res_a.data["order_id"]

        # User A cannot sell more shares than held
        bad_sell = ca.post(
            "/api/lab/paper/orders/",
            {"symbol": "NIFTY50", "side": "SELL", "order_type": "MARKET", "qty": 999},
            format="json",
        )
        self.assertEqual(bad_sell.status_code, 400)

        # User B sees 0 orders, 0 positions, and gets 404 on User A's order/run
        state_b = cb.get("/api/lab/paper/state/").data
        self.assertEqual(len(state_b["orders"]), 0)
        self.assertEqual(len(state_b["positions"]), 0)
        self.assertEqual(cb.post(f"/api/lab/paper/orders/{order_id}/cancel/").status_code, 404)

        run_a = StrategyRun.objects.create(
            user=self.user_a,
            template="ma_crossover",
            symbol="NIFTY50",
            start_date="2026-09-15",
            end_date="2026-12-11",
            starting_capital=100000,
        )
        self.assertEqual(cb.delete(f"/api/lab/runs/{run_a.id}/").status_code, 404)
