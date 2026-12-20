from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("fixed_savings", "0003_fixedsavingscontribution_fsa_source_link_check"),
    ]

    operations = [
        migrations.CreateModel(
            name="FixedSavingsContributionDateCorrection",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("previous_date", models.DateField()),
                ("corrected_date", models.DateField()),
                ("reason", models.TextField()),
                ("corrected_at", models.DateTimeField(default=django.utils.timezone.now)),
                (
                    "contribution",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="date_corrections",
                        to="fixed_savings.fixedsavingscontribution",
                    ),
                ),
                (
                    "corrected_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="fixed_savings_contribution_date_corrections",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("-corrected_at", "-pk")},
        ),
    ]
