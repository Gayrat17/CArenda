import secrets
import string

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

ARENDATOR_ROLES = ("arendator", "owner")


def generate_invite_codes(apps, schema_editor):
    """Every arendator gets a random code; until now invite_code was a copy of tenant_code."""
    User = apps.get_model("users", "User")
    alphabet = string.ascii_letters + string.digits
    for pk in User.objects.filter(role__in=ARENDATOR_ROLES).values_list("pk", flat=True):
        code = "".join(secrets.choice(alphabet) for _ in range(16))
        User.objects.filter(pk=pk).update(invite_code=code)


def restore_tenant_codes(apps, schema_editor):
    """The previous version kept a copy of tenant_code here, and only 12 characters fit."""
    User = apps.get_model("users", "User")
    User.objects.filter(role__in=ARENDATOR_ROLES).update(invite_code=models.F("tenant_code"))


def approve_linked_drivers(apps, schema_editor):
    """Renters already connected to an arendator's driver record become approved links."""
    Driver = apps.get_model("fleet", "Driver")
    ArendatorTenant = apps.get_model("users", "ArendatorTenant")
    pairs = (
        Driver.objects.filter(user__isnull=False)
        .exclude(user_id=models.F("owner_id"))
        .order_by()
        .values_list("owner_id", "user_id")
        .distinct()
    )
    ArendatorTenant.objects.bulk_create(
        [
            ArendatorTenant(arendator_id=owner_id, tenant_id=user_id, status="approved")
            for owner_id, user_id in pairs
        ]
    )


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0015_two_plans_only"),
        ("fleet", "0011_driver_user_many"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="telegram_phone",
            field=models.CharField(
                blank=True,
                default="",
                help_text="From the user's own Telegram contact. phone can also be typed by hand.",
                max_length=25,
                verbose_name="Telegram tasdiqlagan raqam",
            ),
        ),
        migrations.AlterField(
            model_name="user",
            name="invite_code",
            field=models.CharField(
                blank=True,
                db_index=True,
                help_text="Random code of the Arendator's invite link (t.me/<bot>?start=a_<code>)",
                max_length=32,
                null=True,
                unique=True,
                verbose_name="Arendator taklif kodi",
            ),
        ),
        migrations.AlterField(
            model_name="user",
            name="tenant_code",
            field=models.CharField(
                blank=True,
                db_index=True,
                help_text="Public ID of the Arendator, e.g. AR-4829. It does not link anyone.",
                max_length=12,
                null=True,
                unique=True,
                verbose_name="Arendator ID raqami",
            ),
        ),
        migrations.CreateModel(
            name="ArendatorTenant",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("pending", "Kutilmoqda"),
                            ("approved", "Tasdiqlandi"),
                            ("rejected", "Rad etildi"),
                        ],
                        default="pending",
                        max_length=20,
                        verbose_name="Holati",
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="So'rov vaqti"),
                ),
                (
                    "arendator",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="tenant_links",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Arendator",
                    ),
                ),
                (
                    "tenant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="arendator_links",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Ijarachi",
                    ),
                ),
            ],
            options={
                "verbose_name": "Arendator va ijarachi bog'lanishi",
                "verbose_name_plural": "Arendator va ijarachi bog'lanishlari",
                "ordering": ["-created_at"],
                "indexes": [
                    models.Index(
                        fields=["arendator", "status"], name="users_arend_arendat_f9c36f_idx"
                    )
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("arendator", "tenant"), name="unique_arendator_tenant"
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("arendator", models.F("tenant")), _negated=True),
                        name="arendator_tenant_not_self",
                    ),
                ],
            },
        ),
        migrations.RunPython(generate_invite_codes, reverse_code=restore_tenant_codes),
        migrations.RunPython(approve_linked_drivers, reverse_code=migrations.RunPython.noop),
    ]
