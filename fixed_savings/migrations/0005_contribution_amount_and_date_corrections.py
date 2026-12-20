from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("fixed_savings", "0004_fixed_savings_contribution_date_correction"),
    ]

    operations = [
        migrations.RenameModel(
            old_name="FixedSavingsContributionDateCorrection",
            new_name="FixedSavingsContributionCorrection",
        ),
        migrations.AlterField(
            model_name="fixedsavingscontributioncorrection",
            name="contribution",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="corrections",
                to="fixed_savings.fixedsavingscontribution",
            ),
        ),
        migrations.AlterField(
            model_name="fixedsavingscontributioncorrection",
            name="previous_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="fixedsavingscontributioncorrection",
            name="corrected_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="fixedsavingscontributioncorrection",
            name="corrected_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="fixed_savings_contribution_corrections",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="fixedsavingscontributioncorrection",
            name="previous_amount",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name="fixedsavingscontributioncorrection",
            name="corrected_amount",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
    ]
