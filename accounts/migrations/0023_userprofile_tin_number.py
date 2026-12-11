from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0022_statement_email_preference"),
    ]

    operations = [
        migrations.AddField(
            model_name="userprofile",
            name="tin_number",
            field=models.CharField(
                blank=True,
                help_text="Tax Identification Number (TIN), if available.",
                max_length=32,
                null=True,
            ),
        ),
        migrations.AddConstraint(
            model_name="userprofile",
            constraint=models.UniqueConstraint(
                condition=models.Q(tin_number__isnull=False),
                fields=("tin_number",),
                name="uniq_tin_number_when_set",
            ),
        ),
    ]
