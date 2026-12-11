"""
Credit daily compounding interest on Retirement Savings pots.

  python manage.py accrue_retirement_interest
  python manage.py accrue_retirement_interest --date 2026-11-04
  python manage.py accrue_retirement_interest --dry-run
"""
from __future__ import annotations

from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from retirement_savings.services import accrue_all_accounts


class Command(BaseCommand):
    help = "Accrue daily Retirement Savings interest (12.47% p.a. / 365)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            type=str,
            default="",
            help="Accrue through this date (YYYY-MM-DD). Defaults to today.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Estimate today's interest without writing ledger rows.",
        )

    def handle(self, *args, **options):
        raw = (options.get("date") or "").strip()
        if raw:
            try:
                as_of = date.fromisoformat(raw)
            except ValueError as exc:
                raise CommandError(f"Invalid --date {raw!r}. Use YYYY-MM-DD.") from exc
        else:
            as_of = timezone.localdate()

        dry_run = bool(options["dry_run"])
        result = accrue_all_accounts(as_of=as_of, dry_run=dry_run)
        prefix = "DRY RUN · " if dry_run else ""
        self.stdout.write(
            self.style.SUCCESS(
                f"{prefix}RSS interest through {result['as_of']}: "
                f"{result['accounts_touched']} account(s), "
                f"UGX {result['interest_credited']:,.2f}"
            )
        )
