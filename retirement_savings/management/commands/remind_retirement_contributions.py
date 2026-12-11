"""
Create monthly in-app Retirement Savings contribution reminders.

  python manage.py remind_retirement_contributions
  python manage.py remind_retirement_contributions --date 2026-11-01
  python manage.py remind_retirement_contributions --dry-run

Only members who have already made a first deposit are reminded.
Members who already contributed this month (or were already reminded) are skipped.
"""
from __future__ import annotations

from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from retirement_savings.services import send_monthly_contribution_reminders


class Command(BaseCommand):
    help = (
        "Send monthly Retirement Savings contribution reminders to the member "
        "notification inbox (started pots only)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            type=str,
            default="",
            help="Run as of this date (YYYY-MM-DD). Defaults to today.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Count eligible members without creating notifications.",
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
        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN — no notifications will be created"))

        result = send_monthly_contribution_reminders(as_of=as_of, dry_run=dry_run)
        prefix = "DRY RUN · " if dry_run else ""
        self.stdout.write(
            self.style.SUCCESS(
                f"{prefix}RSS monthly reminders for {result['as_of']}: "
                f"{result['sent']} sent, "
                f"{result['skipped_contributed']} already contributed, "
                f"{result['skipped_already']} already reminded"
            )
        )
