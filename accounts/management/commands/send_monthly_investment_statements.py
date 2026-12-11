"""
Email password-protected monthly investment statements to opted-in members.

  python manage.py send_monthly_investment_statements
  python manage.py send_monthly_investment_statements --dry-run
  python manage.py send_monthly_investment_statements --year 2026 --month 10
  python manage.py send_monthly_investment_statements --force

Default period = previous calendar month. Without --year/--month, only runs
during days 1–7 (catch-up) unless --force is passed.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts.statement_emails import send_monthly_investment_statements


class Command(BaseCommand):
    help = (
        "Send monthly encrypted investment statement PDFs to members who opted in "
        "via Profile → Monthly statement emails."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Count eligible members without building PDFs or sending email.",
        )
        parser.add_argument(
            "--year",
            type=int,
            default=0,
            help="Statement year (requires --month). Defaults to previous month.",
        )
        parser.add_argument(
            "--month",
            type=int,
            default=0,
            help="Statement month 1–12 (requires --year).",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Run even outside the day 1–7 catch-up window.",
        )

    def handle(self, *args, **options):
        dry_run = bool(options["dry_run"])
        force = bool(options["force"])
        year = int(options.get("year") or 0) or None
        month = int(options.get("month") or 0) or None

        if (year is None) ^ (month is None):
            raise CommandError("Pass both --year and --month, or neither.")
        if month is not None and not (1 <= month <= 12):
            raise CommandError("--month must be between 1 and 12.")

        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN — no PDFs or emails will be sent"))

        as_of = timezone.localdate()
        result = send_monthly_investment_statements(
            as_of=as_of,
            year=year,
            month=month,
            dry_run=dry_run,
            force_day=force or bool(year and month),
        )

        if result.get("deferred"):
            self.stdout.write(self.style.WARNING(result.get("note") or "Deferred."))
            self.stdout.write(
                f"Period would be {result['period']} (as of {result['as_of']})."
            )
            return

        prefix = "DRY RUN · " if dry_run else ""
        self.stdout.write(
            self.style.SUCCESS(
                f"{prefix}Monthly statements for {result['period']}: "
                f"{result['sent'] or result['dry_run_count']} "
                f"{'would send' if dry_run else 'sent'}, "
                f"{result['skipped']} skipped, {result['failed']} failed "
                f"({result['candidates']} candidates)"
            )
        )
        reasons = result.get("reasons") or {}
        if reasons:
            self.stdout.write("Reasons:")
            for key, count in sorted(reasons.items()):
                self.stdout.write(f"  {key}: {count}")
