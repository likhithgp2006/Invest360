from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.brokers.models import BrokerAccount, UserBrokerCredential
from apps.goals.models import Goal
from apps.portfolio.models import Holding, PortfolioSnapshot, Transaction
from apps.reports.models import GeneratedReport

User = get_user_model()


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload
        self.headers = {}

    def json(self):
        return self._payload


class MultiTenantIsolationAndMFTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(
            username="u_a", email="usera@example.com", password="StrongPassword!123"
        )
        self.user_b = User.objects.create_user(
            username="u_b", email="userb@example.com", password="StrongPassword!123"
        )

        self.acc_a = BrokerAccount.objects.create(
            user=self.user_a,
            broker_code="zerodha",
            broker_name="Zerodha Kite",
            broker_user_id="ZA100",
            connection_type="oauth",
            status="connected",
        )
        self.acc_a.set_access_token("token_user_a")
        self.acc_a.save()

        self.holding_a = Holding.objects.create(
            user=self.user_a,
            broker_account=self.acc_a,
            symbol="RELIANCE",
            company="Reliance Industries",
            quantity=10,
            average_price=2400,
            last_price=2600,
        )
        Transaction.objects.create(
            user=self.user_a,
            broker_account=self.acc_a,
            symbol="RELIANCE",
            company="Reliance Industries",
            tx_type="BUY",
            quantity=10,
            price=2400,
            total_amount=24000,
            executed_at=timezone.now(),
        )
        PortfolioSnapshot.objects.create(
            user=self.user_a, total_invested=24000, current_value=26000, unrealized_pnl=2000
        )
        self.goal_a = Goal.objects.create(
            user=self.user_a, title="User A House", target_amount=500000
        )
        GeneratedReport.objects.create(
            user=self.user_a,
            report_type="complete",
            file_format="pdf",
            title="Complete Investment Report",
            rows_count=1,
        )

    def test_user_b_cannot_see_or_mutate_user_a_data_and_cache_headers_set(self):
        client_b = APIClient()
        client_b.force_authenticate(user=self.user_b)

        # Dashboard is completely empty for User B and has private no-store header
        dash = client_b.get("/api/portfolio/dashboard/")
        self.assertEqual(dash.status_code, 200)
        self.assertIn("no-store", dash["Cache-Control"])
        self.assertIn("private", dash["Cache-Control"])
        self.assertTrue(dash.data["summary"]["is_empty"])
        self.assertEqual(dash.data["summary"]["holdings_count"], 0)
        self.assertEqual(dash.data["summary"]["total_invested"], 0)

        # All list endpoints return 0 items for User B
        self.assertEqual(len(client_b.get("/api/brokers/accounts/").data["accounts"]), 0)
        self.assertEqual(len(client_b.get("/api/portfolio/holdings/").data["holdings"]), 0)
        self.assertEqual(len(client_b.get("/api/portfolio/timeline/").data["transactions"]), 0)
        self.assertEqual(len(client_b.get("/api/portfolio/history/").data["snapshots"]), 0)
        self.assertEqual(len(client_b.get("/api/goals/").data["goals"]), 0)
        self.assertEqual(len(client_b.get("/api/reports/").data["reports"]), 0)

        # Cross-user ID access returns 404
        self.assertEqual(client_b.post(f"/api/brokers/accounts/{self.acc_a.id}/sync/").status_code, 404)
        self.assertEqual(client_b.post(f"/api/brokers/accounts/{self.acc_a.id}/disconnect/").status_code, 404)
        self.assertEqual(client_b.delete(f"/api/brokers/accounts/{self.acc_a.id}/").status_code, 404)
        self.assertEqual(client_b.patch(f"/api/goals/{self.goal_a.id}/", {"title": "Hacked"}, format="json").status_code, 404)
        self.assertEqual(client_b.delete(f"/api/goals/{self.goal_a.id}/").status_code, 404)

    @override_settings(
        GROWW_API_KEY="owner_groww_key",
        GROWW_API_SECRET="owner_groww_secret",
        GROWW_ALLOW_SHARED_PLATFORM_KEY=False,
    )
    def test_groww_blocks_shared_env_key_and_supports_per_user_byok(self):
        client_b = APIClient()
        client_b.force_authenticate(user=self.user_b)

        # Without BYOK, User B cannot use owner's .env Groww key
        res = client_b.post(
            "/api/brokers/connect/",
            {"broker_code": "groww", "consent_accepted": True},
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("Settings", res.data["detail"])

        # User B saves their own encrypted Groww key
        save_res = client_b.post(
            "/api/brokers/credentials/",
            {"broker_code": "groww", "api_key": "userb_key_9999", "api_secret": "userb_sec_8888"},
            format="json",
        )
        self.assertEqual(save_res.status_code, 200)
        self.assertNotIn("userb_sec_8888", str(save_res.data))
        self.assertNotIn("userb_key_9999", str(save_res.data))

        cred = UserBrokerCredential.objects.get(user=self.user_b, broker_code="groww")
        self.assertEqual(cred.get_api_key(), "userb_key_9999")
        self.assertEqual(cred.get_api_secret(), "userb_sec_8888")

        # Now User B can connect Groww with their own key
        conn_res = client_b.post(
            "/api/brokers/connect/",
            {"broker_code": "groww", "consent_accepted": True},
            format="json",
        )
        self.assertEqual(conn_res.status_code, 200)

    @override_settings(ZERODHA_API_KEY="kite_k", ZERODHA_API_SECRET="kite_s")
    def test_oauth_state_expiry_and_cross_user_broker_uid_blocked(self):
        client_b = APIClient()
        client_b.force_authenticate(user=self.user_b)

        # Expired state is rejected
        expired_acc = BrokerAccount.objects.create(
            user=self.user_b,
            broker_code="zerodha",
            broker_name="Zerodha Kite",
            status="pending",
            oauth_state="expired_state_123",
            oauth_state_expires_at=timezone.now() - timedelta(minutes=1),
        )
        cb_exp = client_b.get("/api/brokers/zerodha/callback/?request_token=r1&state=expired_state_123")
        self.assertEqual(cb_exp.status_code, 302)
        self.assertIn("oauth=error", cb_exp["Location"])
        expired_acc.refresh_from_db()
        self.assertEqual(expired_acc.oauth_state, "")

        # Connecting User A's broker_user_id (ZA100) to User B is blocked
        valid_acc = BrokerAccount.objects.create(
            user=self.user_b,
            broker_code="zerodha",
            broker_name="Zerodha Kite",
            status="pending",
            oauth_state="valid_state_456",
            oauth_state_expires_at=timezone.now() + timedelta(minutes=5),
        )

        def mock_req(method, url, **kwargs):
            if url.endswith("/session/token"):
                return FakeResponse(200, {"status": "success", "data": {"access_token": "tok_b", "user_id": "ZA100"}})
            if url.endswith("/user/profile"):
                return FakeResponse(200, {"status": "success", "data": {"user_id": "ZA100", "user_name": "User A"}})
            return FakeResponse(200, {"status": "success", "data": []})

        with patch("apps.brokers.adapters.base.requests.request", side_effect=mock_req):
            cb_dup = client_b.get("/api/brokers/zerodha/callback/?request_token=r2&state=valid_state_456")
        self.assertEqual(cb_dup.status_code, 302)
        self.assertIn("oauth=error", cb_dup["Location"])
        valid_acc.refresh_from_db()
        self.assertEqual(valid_acc.status, "disconnected")
        self.assertEqual(valid_acc.get_access_token(), "")

    def test_mutual_funds_import_and_dashboard_split(self):
        client_b = APIClient()
        client_b.force_authenticate(user=self.user_b)

        acc_mf = BrokerAccount.objects.create(
            user=self.user_b,
            broker_code="cas_upload",
            broker_name="CAMS CAS",
            account_label="Groww MF",
            connection_type="cas_upload",
            status="csv_only",
        )
        mf_csv = (
            b"scheme_name,isin,folio,units,avg_price,current_nav\n"
            b"Parag Parikh Flexi Cap Direct Growth,INF879O01027,123456/78,100,55.00,72.50\n"
            b"HDFC Nifty 50 Index Direct Growth,INF179K01Z79,987654/12,50,150.00,180.00\n"
        )
        f = SimpleUploadedFile("mf.csv", mf_csv, content_type="text/csv")
        imp = client_b.post(
            "/api/portfolio/import/",
            {"account_id": acc_mf.id, "import_mode": "mutual_funds", "file": f},
        )
        self.assertEqual(imp.status_code, 200)
        self.assertEqual(imp.data["imported_count"], 2)

        mf_res = client_b.get("/api/portfolio/mutual-funds/")
        self.assertEqual(mf_res.status_code, 200)
        self.assertFalse(mf_res.data["is_empty"])
        self.assertEqual(mf_res.data["funds_count"], 2)
        self.assertEqual(mf_res.data["total_invested"], 13000.0)
        self.assertEqual(mf_res.data["current_value"], 16250.0)

        dash_b = client_b.get("/api/portfolio/dashboard/")
        self.assertEqual(dash_b.data["summary"]["mutual_funds_summary"]["count"], 2)
        self.assertEqual(dash_b.data["summary"]["stocks_summary"]["count"], 0)
