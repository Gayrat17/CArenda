from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.users.models import User, is_superadmin_telegram_id


class IsOnboarded(BasePermission):
    """
    Blocks API access if user has not completed onboarding (is_onboarded=False)
    or has not provided/confirmed their phone number.
    Superusers and Superadmins bypass this check.
    """

    message = "Iltimos, avval ro'yxatdan o'tish (onboarding) jarayonini yakunlang."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        if getattr(user, "is_superuser", False) or is_superadmin_telegram_id(
            getattr(user, "telegram_id", None)
        ):
            return True
        phone = getattr(user, "phone_number", None) or getattr(user, "phone", None)
        if not phone:
            return False
        role = (getattr(user, "role", "") or "").lower()
        if role in (User.RoleChoices.ARENDATOR, "owner"):
            return True
        return bool(getattr(user, "is_onboarded", False))


class IsArendatorOnly(BasePermission):
    """
    Allows access strictly to Arendator owners (blocks user / ijarachi drivers).
    Superadmins can access.
    """

    message = (
        "Ushbu bo'lim faqat arendatorlar uchun mo'ljallangan. Ijarachilar uchun ruxsat etilmagan."
    )

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        if getattr(user, "is_superuser", False) or is_superadmin_telegram_id(
            getattr(user, "telegram_id", None)
        ):
            return True
        role = (getattr(user, "role", "") or "").lower()
        if role in (User.RoleChoices.IJARACHI, User.RoleChoices.USER):
            return False
        return role in (User.RoleChoices.ARENDATOR, "owner")


IsArendator = IsArendatorOnly


class IsIjarachiOnly(BasePermission):
    """
    Strictly restricts endpoints to Ijarachi accounts in read-only (SAFE_METHODS) mode.
    Mutating methods (POST, PUT, PATCH, DELETE) are rejected.
    """

    message = "Bu bo'lim faqat ijarachilar uchun."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        if request.method not in SAFE_METHODS:
            return False
        if getattr(user, "is_superuser", False) or is_superadmin_telegram_id(
            getattr(user, "telegram_id", None)
        ):
            return True
        role = (getattr(user, "role", "") or "").lower()
        return role in (User.RoleChoices.IJARACHI, User.RoleChoices.USER)


IsIjarachi = IsIjarachiOnly


class IsSuperAdminUser(BasePermission):
    """
    Allows access strictly to verified Superadmins:
    request.user is authenticated and is_superuser, or has role == 'superadmin'.
    """

    message = "Ushbu bo'lim faqat vakolatli Superadmin uchun mo'ljallangan."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        return bool(
            getattr(user, "is_superuser", False)
            or getattr(user, "role", "") == User.RoleChoices.SUPERADMIN
            or getattr(user, "role", "") == "superadmin"
            or is_superadmin_telegram_id(getattr(user, "telegram_id", None))
        )


IsSuperAdmin = IsSuperAdminUser
IsSuperAdminOnly = IsSuperAdminUser


class IsActiveSubscriptionOrTrial(BasePermission):
    """
    Blocks all mutating requests (POST, PUT, PATCH, DELETE) for Arendators
    if is_frozen=True or their subscription (free trial or standart) has expired.
    Read-only (SAFE_METHODS) requests are allowed so the lessor can view existing data.
    Superusers bypass this check.
    """

    message = "Obuna muddatingiz tugagan. Ushbu amal uchun Standart tarifga o'ting."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        if getattr(user, "is_superuser", False) or is_superadmin_telegram_id(
            getattr(user, "telegram_id", None)
        ):
            return True
        if request.method in SAFE_METHODS:
            return True
        owner = getattr(user, "tenant_owner", user)
        if getattr(owner, "is_frozen", False):
            self.message = (
                "Hisobingiz muzlatilgan. Qayta ochish uchun administrator bilan bog'laning."
            )
            return False
        return bool(getattr(owner, "is_subscription_active", False))
