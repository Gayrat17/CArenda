"""Helpers shared by the test modules of several apps."""

from apps.fleet.models import Driver
from apps.users.models import ArendatorTenant, User


def approve_driver(driver: Driver) -> Driver:
    """Gives the driver a Telegram account whose request the arendator approved.

    Contracts are allowed only for such drivers. An account that is already linked is kept.
    """
    if driver.user_id is None:
        driver.user = User.objects.create(
            username=f"renter_{driver.pk}",
            telegram_id=9_000_000_000 + driver.pk,
            full_name=driver.full_name,
            phone=driver.phone,
            role=User.RoleChoices.IJARACHI,
            is_registered=True,
            is_onboarded=True,
        )
        driver.save(update_fields=["user"])
    ArendatorTenant.objects.update_or_create(
        arendator_id=driver.owner_id,
        tenant_id=driver.user_id,
        defaults={"status": ArendatorTenant.Status.APPROVED},
    )
    return driver
