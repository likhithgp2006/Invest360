from django.core.management.base import BaseCommand

from apps.brokers.models import BrokerAccount
from apps.brokers.sync_service import sync_broker_account


class Command(BaseCommand):
    help = "Scheduled sync for all connected OAuth broker accounts."

    def add_arguments(self, parser):
        parser.add_argument(
            "--user-id",
            type=int,
            default=None,
            help="Optional user ID to restrict sync to a single user.",
        )

    def handle(self, *args, **options):
        qs = BrokerAccount.objects.filter(
            connection_type="oauth", status="connected"
        ).select_related("user")
        if options["user_id"]:
            qs = qs.filter(user_id=options["user_id"])

        total = qs.count()
        self.stdout.write(f"Starting scheduled broker sync for {total} account(s)...")
        for account in qs:
            res = sync_broker_account(account)
            self.stdout.write(
                f"  Account #{res['account_id']} ({res['broker']}): {res['status']} "
                f"(holdings={res['synced_count']})"
            )
        self.stdout.write(self.style.SUCCESS("Scheduled sync complete."))
