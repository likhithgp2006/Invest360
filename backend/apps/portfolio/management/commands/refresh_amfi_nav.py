from django.core.management.base import BaseCommand

from apps.portfolio.amfi_nav import refresh_amfi_nav_cache
from apps.portfolio.models import Holding


class Command(BaseCommand):
    help = "Refresh daily AMFI Mutual Fund NAVs and update mutual fund holdings."

    def handle(self, *args, **options):
        count = refresh_amfi_nav_cache(force=True)
        self.stdout.write(f"Loaded {count} AMFI NAV entries.")
        from apps.portfolio.amfi_nav import lookup_amfi_nav

        updated = 0
        for h in Holding.objects.filter(asset_type="mutual_fund"):
            nav, nav_dt = lookup_amfi_nav(isin=h.isin, scheme_name=h.company)
            if nav is not None:
                h.last_price = nav
                h.price_timestamp = nav_dt
                h.save(update_fields=["last_price", "price_timestamp", "updated_at"])
                updated += 1
        self.stdout.write(self.style.SUCCESS(f"Updated NAV on {updated} mutual fund holding(s)."))
