from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.brokers.models import BrokerAccount
from apps.goals.models import Goal
from apps.portfolio.models import Holding, PortfolioSnapshot

User = get_user_model()


class AuthAndPrivacyTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_register_login_and_delete_all_data(self):
        # Register
        reg_res = self.client.post(
            "/api/auth/register/",
            {
                "full_name": "Priya Nair",
                "email": "priya@example.com",
                "password": "StrongPassword!123",
                "privacy_accepted": True,
            },
            format="json",
        )
        self.assertEqual(reg_res.status_code, 201)
        access = reg_res.data["tokens"]["access"]

        # Login
        login_res = self.client.post(
            "/api/auth/login/",
            {"email": "priya@example.com", "password": "StrongPassword!123"},
            format="json",
        )
        self.assertEqual(login_res.status_code, 200)

        # Authenticated dashboard for new user is strictly empty (no demo data)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        dash_res = self.client.get("/api/portfolio/dashboard/")
        self.assertEqual(dash_res.status_code, 200)
        self.assertTrue(dash_res.data["summary"]["is_empty"])
        self.assertEqual(dash_res.data["summary"]["total_invested"], 0)
        self.assertEqual(dash_res.data["summary"]["holdings_count"], 0)

        # Create account, holding, snapshot, goal, then delete-all-data
        user = User.objects.get(email="priya@example.com")
        acc = BrokerAccount.objects.create(
            user=user,
            broker_code="zerodha",
            broker_name="Zerodha Kite",
            connection_type="oauth",
            status="connected",
        )
        acc.set_access_token("secret_broker_token_abc")
        acc.save()
        Holding.objects.create(
            user=user,
            broker_account=acc,
            symbol="TCS",
            company="TCS",
            quantity=2,
            average_price=3500,
            last_price=3800,
        )
        PortfolioSnapshot.objects.create(
            user=user, total_invested=7000, current_value=7600, unrealized_pnl=600
        )
        Goal.objects.create(user=user, title="Travel", target_amount=50000)

        del_res = self.client.post(
            "/api/auth/delete-all-data/", {"delete_account": False}, format="json"
        )
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(BrokerAccount.objects.filter(user=user).count(), 0)
        self.assertEqual(Holding.objects.filter(user=user).count(), 0)
        self.assertEqual(PortfolioSnapshot.objects.filter(user=user).count(), 0)
        self.assertEqual(Goal.objects.filter(user=user).count(), 0)
