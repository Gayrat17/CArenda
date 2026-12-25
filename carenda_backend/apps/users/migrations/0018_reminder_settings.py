import django.core.validators
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    """The defaults are how the reminders worked before they could be chosen."""

    dependencies = [
        ("users", "0017_remove_user_tenant_code"),
    ]

    operations = [
        migrations.AddField(
            model_name="usersetting",
            name="reminder_hour",
            field=models.PositiveSmallIntegerField(
                default=9,
                validators=[
                    django.core.validators.MinValueValidator(7),
                    django.core.validators.MaxValueValidator(21),
                ],
                verbose_name="Eslatma soati (Toshkent vaqti)",
            ),
        ),
        migrations.AddField(
            model_name="usersetting",
            name="reminder_days_before",
            field=models.PositiveSmallIntegerField(
                choices=[
                    (0, "Eslatilmasin"),
                    (1, "1 kun oldin"),
                    (3, "3 kun oldin"),
                    (5, "5 kun oldin"),
                    (7, "7 kun oldin"),
                ],
                default=7,
                verbose_name="To'lov kunidan oldin",
            ),
        ),
        migrations.AddField(
            model_name="usersetting",
            name="reminder_on_due_day",
            field=models.BooleanField(default=True, verbose_name="To'lov kuni"),
        ),
        migrations.AddField(
            model_name="usersetting",
            name="reminder_overdue_every",
            field=models.PositiveSmallIntegerField(
                choices=[
                    (0, "Eslatilmasin"),
                    (1, "Har kuni"),
                    (3, "3 kunda bir marta"),
                    (7, "Haftada bir marta"),
                ],
                default=1,
                verbose_name="Muddati o'tganda",
            ),
        ),
        migrations.AddField(
            model_name="usersetting",
            name="daily_summary",
            field=models.BooleanField(
                default=True, verbose_name="Arendatorning o'ziga kunlik ro'yxat"
            ),
        ),
        # In two steps, so that the present rows stay empty and nobody misses a day because of
        # the update; only new rows start as done.
        migrations.AddField(
            model_name="usersetting",
            name="reminders_done_on",
            field=models.DateField(
                blank=True, null=True, verbose_name="Eslatmalar yuborib bo'lingan kun"
            ),
        ),
        migrations.AlterField(
            model_name="usersetting",
            name="reminders_done_on",
            field=models.DateField(
                blank=True,
                default=django.utils.timezone.localdate,
                null=True,
                verbose_name="Eslatmalar yuborib bo'lingan kun",
            ),
        ),
    ]
