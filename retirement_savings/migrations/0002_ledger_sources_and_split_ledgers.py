from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def classify_existing_entries(apps, schema_editor):
    Entry = apps.get_model("retirement_savings", "RetirementLedgerEntry")
    alias = schema_editor.connection.alias
    Entry.objects.using(alias).filter(entry_type="interest").update(
        entry_source="automatic"
    )
    Entry.objects.using(alias).filter(
        entry_type="contribution", main_account_transaction__isnull=False
    ).update(entry_source="main_account")
    Entry.objects.using(alias).filter(
        entry_type="contribution", main_account_transaction__isnull=True
    ).update(entry_source="admin")


class Migration(migrations.Migration):
    dependencies = [
        ("retirement_savings", "0001_initial_rss_daily_interest"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="retirementledgerentry",
            name="entry_source",
            field=models.CharField(
                choices=[
                    ("main_account", "Member · Main Account"),
                    ("admin", "Admin recorded"),
                    ("automatic", "Automatic interest"),
                ],
                db_index=True,
                default="automatic",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="retirementledgerentry",
            name="created_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="retirement_ledger_entries_recorded",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(classify_existing_entries, migrations.RunPython.noop),
    ]
