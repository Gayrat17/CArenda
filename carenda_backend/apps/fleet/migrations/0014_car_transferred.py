from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("fleet", "0013_fill_payment_history"),
    ]

    operations = [
        migrations.AddField(
            model_name="contract",
            name="transferred_on",
            field=models.DateField(
                blank=True,
                help_text="Paid in full, and the car has become the renter's own",
                null=True,
                verbose_name="Mashina ijarachiga o'tgan kun",
            ),
        ),
        migrations.AlterField(
            model_name="car",
            name="status",
            field=models.CharField(
                choices=[
                    ("available", "Bo'sh"),
                    ("rented", "Ijarada"),
                    ("maintenance", "Ta'mirda"),
                    ("transferred", "Ijarachiga o'tgan"),
                ],
                db_index=True,
                default="available",
                max_length=20,
                verbose_name="Status",
            ),
        ),
    ]
