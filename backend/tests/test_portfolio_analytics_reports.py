from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from apps.brokers.models import BrokerAccount
from apps.portfolio.models import Holding

User = get_user_model()


class PortfolioAnalyticsAndReportsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="u_ana", email="ana@example.com", password="StrongPassword!123"
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

        self.acc_groww = BrokerAccount.objects.create(
            user=self.user,
            broker_code="groww",
            broker_name="Groww",
            account_label="Groww Equity",
            connection_type="csv_only",
            status="csv_only",
        )
        self.acc_zerodha = BrokerAccount.objects.create(
            user=self.user,
            broker_code="zerodha",
            broker_name="Zerodha Kite",
            account_label="Zerodha Demat",
            connection_type="csv_only",
            status="csv_only",
        )

    def test_csv_import_duplicates_analytics_simulator_goals_and_reports(self):
        # 1. Import real-format test fixture CSV (isolated inside tests/)
        csv_groww = (
            b"symbol,isin,quantity,average_price,last_price\n"
            b"HDFCBANK,INE040A01034,10,1500,1650\n"
            b"TCS,INE467B01029,5,3600,3900\n"
        )
        f1 = SimpleUploadedFile("groww.csv", csv_groww, content_type="text/csv")
        imp1 = self.client.post(
            "/api/portfolio/import/",
            {"account_id": self.acc_groww.id, "import_mode": "holdings", "file": f1},
        )
        self.assertEqual(imp1.status_code, 200)
        self.assertEqual(imp1.data["imported_count"], 2)

        # Second broker also holds HDFCBANK (duplicate across brokers) + unpriced custom stock
        csv_zerodha = (
            b"tradingsymbol,isin,qty,avg_price,ltp\n"
            b"HDFCBANK,INE040A01034,10,1520,1650\n"
            b"UNLISTEDX,,5,200,\n"
        )
        f2 = SimpleUploadedFile("zerodha.csv", csv_zerodha, content_type="text/csv")
        imp2 = self.client.post(
            "/api/portfolio/import/",
            {"account_id": self.acc_zerodha.id, "import_mode": "holdings", "file": f2},
        )
        self.assertEqual(imp2.status_code, 200)
        self.assertEqual(imp2.data["imported_count"], 2)

        # Verify unavailable price flag on UNLISTEDX
        unlisted = Holding.objects.get(user=self.user, symbol="UNLISTEDX")
        self.assertFalse(unlisted.price_available)
        self.assertEqual(unlisted.sector, "Unclassified")

        # 2. Duplicate Detector
        dup_res = self.client.get("/api/portfolio/duplicates/")
        self.assertEqual(dup_res.status_code, 200)
        self.assertEqual(dup_res.data["count"], 1)
        self.assertEqual(dup_res.data["duplicates"][0]["symbol"], "HDFCBANK")
        self.assertEqual(dup_res.data["duplicates"][0]["accounts_count"], 2)

        # 3. Analytics & Health Score
        an_res = self.client.get("/api/portfolio/analytics/")
        self.assertEqual(an_res.status_code, 200)
        self.assertFalse(an_res.data["is_empty"])
        self.assertEqual(an_res.data["highest_sector"]["sector"], "Banking & Financial Services")
        self.assertIsNotNone(an_res.data["health_score"]["score"])

        # 4. What-if Simulator
        sim_res = self.client.post(
            "/api/portfolio/simulate/",
            {"adjustments": [{"symbol": "TCS", "delta_amount": 30000}]},
            format="json",
        )
        self.assertEqual(sim_res.status_code, 200)
        self.assertGreater(
            sim_res.data["simulated"]["total_value"],
            sim_res.data["baseline"]["total_value"],
        )

        # 5. Goal tracking linked to TCS
        goal_res = self.client.post(
            "/api/goals/",
            {
                "title": "Education Fund",
                "category": "education",
                "target_amount": "50000.00",
                "linked_symbols": ["TCS"],
            },
            format="json",
        )
        self.assertEqual(goal_res.status_code, 201)
        self.assertEqual(goal_res.data["goal"]["current_amount"], 19500.0)

        # 6. PDF & Excel Reports
        pdf_res = self.client.post(
            "/api/reports/generate/",
            {"report_type": "complete", "file_format": "pdf"},
            format="json",
        )
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res["Content-Type"], "application/pdf")
        self.assertTrue(pdf_res.content.startswith(b"%PDF"))

        xlsx_res = self.client.post(
            "/api/reports/generate/",
            {"report_type": "tax_summary", "file_format": "xlsx"},
            format="json",
        )
        self.assertEqual(xlsx_res.status_code, 200)
        self.assertIn("spreadsheetml", xlsx_res["Content-Type"])
