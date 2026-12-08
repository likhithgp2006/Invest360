from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.brokers.encryption import decrypt_token, encrypt_token
from apps.brokers.models import BrokerAccount
from apps.portfolio.models import Holding, PortfolioSnapshot, Transaction

User = get_user_model()


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload
        self.headers = {}

    def json(self):
        return self._payload


class BrokerAdaptersAndSyncTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="u_test1", email="investor@example.com", password="StrongPassword!123"
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_fernet_token_encryption_roundtrip(self):
        raw = "kite_live_access_token_xyz_123"
        enc = encrypt_token(raw)
        self.assertNotEqual(enc, raw)
        self.assertNotIn(raw, enc)
        self.assertEqual(decrypt_token(enc), raw)

    @override_settings(
        ZERODHA_API_KEY="kite_key_test",
        ZERODHA_API_SECRET="kite_secret_test",
    )
    def test_zerodha_oauth_connect_requires_consent_and_syncs_holdings(self):
        # Missing consent is rejected
        bad_res = self.client.post(
            "/api/brokers/connect/",
            {"broker_code": "zerodha", "consent_accepted": False},
            format="json",
        )
        self.assertEqual(bad_res.status_code, 400)

        # Valid consent initiates OAuth URL
        conn_res = self.client.post(
            "/api/brokers/connect/",
            {"broker_code": "zerodha", "consent_accepted": True, "account_label": "My Kite"},
            format="json",
        )
        self.assertEqual(conn_res.status_code, 200)
        self.assertIn("kite.trade/connect/login", conn_res.data["auth_url"])

        account = BrokerAccount.objects.get(id=conn_res.data["account_id"])
        state = account.oauth_state
        self.assertTrue(len(state) > 10)

        def mock_request(method, url, **kwargs):
            if url.endswith("/session/token"):
                return FakeResponse(200, {"status": "success", "data": {"access_token": "kite_tok_1", "user_id": "ZK1001"}})
            if url.endswith("/user/profile"):
                return FakeResponse(200, {"status": "success", "data": {"user_id": "ZK1001", "user_name": "Investor"}})
            if url.endswith("/portfolio/holdings"):
                return FakeResponse(
                    200,
                    {
                        "status": "success",
                        "data": [
                            {
                                "tradingsymbol": "INFY",
                                "isin": "INE009A01021",
                                "exchange": "NSE",
                                "quantity": 10,
                                "t1_quantity": 0,
                                "average_price": 1400,
                                "last_price": 1550,
                            }
                        ],
                    },
                )
            if url.endswith("/mf/holdings"):
                return FakeResponse(200, {"status": "success", "data": []})
            if url.endswith("/portfolio/positions"):
                return FakeResponse(200, {"status": "success", "data": {"net": []}})
            if url.endswith("/trades"):
                return FakeResponse(
                    200,
                    {
                        "status": "success",
                        "data": [
                            {
                                "trade_id": "TRD-901",
                                "tradingsymbol": "INFY",
                                "exchange": "NSE",
                                "transaction_type": "BUY",
                                "quantity": 5,
                                "average_price": 1450,
                                "fill_timestamp": "2026-12-01 10:15:00",
                            }
                        ],
                    },
                )
            return FakeResponse(200, {})

        with patch("apps.brokers.adapters.base.requests.request", side_effect=mock_request):
            cb_res = self.client.get(
                f"/api/brokers/zerodha/callback/?request_token=req_123&state={state}"
            )
            self.assertEqual(cb_res.status_code, 302)
            self.assertIn("oauth=success", cb_res["Location"])

        account.refresh_from_db()
        self.assertEqual(account.status, "connected")
        self.assertEqual(account.broker_user_id, "ZK1001")
        self.assertEqual(account.get_access_token(), "kite_tok_1")
        self.assertEqual(Holding.objects.filter(broker_account=account).count(), 1)
        self.assertEqual(PortfolioSnapshot.objects.filter(user=self.user).count(), 1)
        self.assertTrue(Transaction.objects.filter(external_trade_id="TRD-901", is_confirmed=True).exists())

        # Disconnect clears encrypted token
        with patch("apps.brokers.adapters.base.requests.request", return_value=FakeResponse(200, {"status": "success"})):
            disc_res = self.client.post(f"/api/brokers/accounts/{account.id}/disconnect/")
        self.assertEqual(disc_res.status_code, 200)
        account.refresh_from_db()
        self.assertEqual(account.status, "disconnected")
        self.assertEqual(account.get_access_token(), "")

    @override_settings(UPSTOX_CLIENT_ID="up_id", UPSTOX_CLIENT_SECRET="up_sec")
    def test_expired_token_marks_account_token_expired(self):
        acc = BrokerAccount.objects.create(
            user=self.user,
            broker_code="upstox",
            broker_name="Upstox",
            connection_type="oauth",
            status="connected",
        )
        acc.set_access_token("expired_tok")
        acc.save()

        with patch(
            "apps.brokers.adapters.base.requests.request",
            return_value=FakeResponse(401, {"message": "Token expired"}),
        ):
            res = self.client.post(f"/api/brokers/accounts/{acc.id}/sync/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["result"]["status"], "token_expired")
        acc.refresh_from_db()
        self.assertEqual(acc.status, "token_expired")

    @override_settings(
        UPSTOX_CLIENT_ID="up_id",
        UPSTOX_CLIENT_SECRET="up_sec",
        GROWW_API_KEY="gr_key",
        GROWW_API_SECRET="gr_sec",
    )
    def test_upstox_and_groww_sync_with_snapshot_inferred_timeline_and_partial_failure(self):
        upstox_acc = BrokerAccount.objects.create(
            user=self.user,
            broker_code="upstox",
            broker_name="Upstox",
            connection_type="oauth",
            status="connected",
        )
        upstox_acc.set_access_token("up_tok")
        upstox_acc.save()

        groww_acc = BrokerAccount.objects.create(
            user=self.user,
            broker_code="groww",
            broker_name="Groww",
            connection_type="oauth",
            status="connected",
        )
        groww_acc.set_access_token("gr_tok")
        groww_acc.save()

        # First sync: Upstox returns 10 TCS, Groww returns 500 error (partial failure)
        def first_sync_mock(method, url, **kwargs):
            if "upstox.com" in url and "long-term-holdings" in url:
                return FakeResponse(
                    200,
                    {
                        "data": [
                            {
                                "trading_symbol": "TCS",
                                "isin": "INE467B01029",
                                "exchange": "NSE",
                                "company_name": "Tata Consultancy Services",
                                "quantity": 10,
                                "average_price": 3500,
                                "last_price": 3900,
                            }
                        ]
                    },
                )
            if "upstox.com" in url:
                return FakeResponse(200, {"data": []})
            if "groww.in" in url:
                return FakeResponse(503, {"message": "Upstream maintenance"})
            return FakeResponse(200, {})

        with patch("apps.brokers.adapters.base.requests.request", side_effect=first_sync_mock):
            with patch("apps.brokers.adapters.base.time.sleep"):
                res = self.client.post("/api/brokers/sync-all/")
        self.assertEqual(res.status_code, 200)
        statuses = {r["broker"]: r["status"] for r in res.data["results"]}
        self.assertEqual(statuses["Upstox"], "connected")
        self.assertEqual(statuses["Groww"], "sync_failed")

        # Second sync: Upstox quantity increases from 10 to 15 without tradebook -> snapshot_inferred
        # Groww recovers and returns 5 SBIN
        def second_sync_mock(method, url, **kwargs):
            if "upstox.com" in url and "long-term-holdings" in url:
                return FakeResponse(
                    200,
                    {
                        "data": [
                            {
                                "trading_symbol": "TCS",
                                "isin": "INE467B01029",
                                "exchange": "NSE",
                                "company_name": "Tata Consultancy Services",
                                "quantity": 15,
                                "average_price": 3550,
                                "last_price": 3920,
                            }
                        ]
                    },
                )
            if "upstox.com" in url:
                return FakeResponse(200, {"data": []})
            if "groww.in" in url and "holdings/user" in url:
                return FakeResponse(
                    200,
                    {
                        "payload": [
                            {
                                "trading_symbol": "SBIN",
                                "isin": "INE062A01020",
                                "exchange": "NSE",
                                "quantity": 5,
                                "average_price": 750,
                                "last_price": 810,
                            }
                        ]
                    },
                )
            if "groww.in" in url:
                return FakeResponse(200, {"payload": []})
            return FakeResponse(200, {})

        with patch("apps.brokers.adapters.base.requests.request", side_effect=second_sync_mock):
            res2 = self.client.post("/api/brokers/sync-all/")
        self.assertEqual(res2.status_code, 200)
        statuses2 = {r["broker"]: r["status"] for r in res2.data["results"]}
        self.assertEqual(statuses2["Upstox"], "connected")
        self.assertEqual(statuses2["Groww"], "connected")

        inferred_tx = Transaction.objects.filter(
            user=self.user, symbol="TCS", source="snapshot_inferred", is_confirmed=False
        ).first()
        self.assertIsNotNone(inferred_tx)
        self.assertEqual(float(inferred_tx.quantity), 5.0)

