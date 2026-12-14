from django.db import migrations, models


def merge_legacy_plans(apps, schema_editor):
    """Only Free and Standart remain: trial -> free, basic/pro -> standard."""
    User = apps.get_model("users", "User")
    SubscriptionRequest = apps.get_model("users", "SubscriptionRequest")
    User.objects.filter(plan__in=("basic", "pro")).update(plan="standard")
    User.objects.exclude(plan__in=("free", "standard")).update(plan="free")
    SubscriptionRequest.objects.exclude(plan_type="standard").update(plan_type="standard")


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0014_paynet_qr_image_extension"),
    ]

    operations = [
        migrations.RunPython(merge_legacy_plans, reverse_code=migrations.RunPython.noop),
        migrations.AlterField(
            model_name="user",
            name="plan",
            field=models.CharField(
                choices=[("free", "Free"), ("standard", "Standart")],
                default="free",
                max_length=20,
                verbose_name="Subscription Plan",
            ),
        ),
        migrations.AlterField(
            model_name="subscriptionrequest",
            name="plan_type",
            field=models.CharField(
                choices=[("standard", "Standart")],
                default="standard",
                max_length=20,
                verbose_name="So'ralgan tarif",
            ),
        ),
    ]
