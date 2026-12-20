from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0024_alter_memberemailnotification_event_type"),
        ("fixed_savings", "0005_contribution_amount_and_date_corrections"),
    ]

    operations = [
        migrations.AddField(
            model_name="fixedsavingscontributioncorrection",
            name="previous_receipt_number",
            field=models.CharField(blank=True, max_length=64, null=True),
        ),
        migrations.AddField(
            model_name="fixedsavingscontributioncorrection",
            name="corrected_receipt_number",
            field=models.CharField(blank=True, max_length=64, null=True),
        ),
        migrations.AddField(
            model_name="fixedsavingscontributioncorrection",
            name="previous_user_profile",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="fixed_savings_contribution_corrections_from",
                to="accounts.userprofile",
            ),
        ),
        migrations.AddField(
            model_name="fixedsavingscontributioncorrection",
            name="corrected_user_profile",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="fixed_savings_contribution_corrections_to",
                to="accounts.userprofile",
            ),
        ),
    ]
