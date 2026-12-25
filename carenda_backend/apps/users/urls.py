from django.urls import path

from apps.users.views import (
    CompleteOnboardingAPIView,
    InviteQrAPIView,
    InviteShareAPIView,
    LogoutAPIView,
    MeAPIView,
    PaymentSettingsAPIView,
    SubscriptionRequestAPIView,
    SubscriptionStatusAPIView,
    SuperadminActionsAPIView,
    SuperadminApproveRequestAPIView,
    SuperadminArendatorsAPIView,
    SuperadminGrantSubscriptionAPIView,
    SuperadminIncomeAPIView,
    SuperadminRejectRequestAPIView,
    SuperadminSettingsAPIView,
    SuperadminSubscriptionRequestsAPIView,
    SuperadminToggleFreezeAPIView,
    SuperadminTriggerNotificationsAPIView,
    SwitchRoleAPIView,
    TelegramAuthAPIView,
    TenantRequestDecisionAPIView,
    TenantRequestsAPIView,
)

urlpatterns = [
    path("me/", MeAPIView.as_view(), name="user-me"),
    path("auth/telegram/", TelegramAuthAPIView.as_view(), name="auth-telegram"),
    path("auth/logout/", LogoutAPIView.as_view(), name="auth-logout"),
    path("auth/switch-role/", SwitchRoleAPIView.as_view(), name="auth-switch-role"),
    path("auth/reset-role/", SwitchRoleAPIView.as_view(), name="auth-reset-role"),
    path(
        "auth/complete-onboarding/",
        CompleteOnboardingAPIView.as_view(),
        name="auth-complete-onboarding",
    ),
    path("invite/qr/", InviteQrAPIView.as_view(), name="invite-qr"),
    path("invite/share/", InviteShareAPIView.as_view(), name="invite-share"),
    path("invite/requests/", TenantRequestsAPIView.as_view(), name="invite-requests"),
    path(
        "invite/requests/<int:pk>/",
        TenantRequestDecisionAPIView.as_view(),
        name="invite-request-decision",
    ),
    path(
        "subscriptions/settings/", PaymentSettingsAPIView.as_view(), name="subscription-settings"
    ),
    path(
        "subscriptions/payment-settings/",
        PaymentSettingsAPIView.as_view(),
        name="subscription-payment-settings",
    ),
    path(
        "subscriptions/request/", SubscriptionRequestAPIView.as_view(), name="subscription-request"
    ),
    path("subscriptions/status/", SubscriptionStatusAPIView.as_view(), name="subscription-status"),
    path(
        "subscriptions/my-status/",
        SubscriptionStatusAPIView.as_view(),
        name="subscription-my-status",
    ),
    # Superadmin APIs
    path(
        "superadmin/arendators/",
        SuperadminArendatorsAPIView.as_view(),
        name="superadmin-arendators",
    ),
    path(
        "superadmin/arendators/<int:pk>/toggle-freeze/",
        SuperadminToggleFreezeAPIView.as_view(),
        name="superadmin-toggle-freeze",
    ),
    path(
        "superadmin/arendators/<int:pk>/grant-subscription/",
        SuperadminGrantSubscriptionAPIView.as_view(),
        name="superadmin-grant-subscription",
    ),
    path("superadmin/actions/", SuperadminActionsAPIView.as_view(), name="superadmin-actions"),
    path("superadmin/income/", SuperadminIncomeAPIView.as_view(), name="superadmin-income"),
    path("superadmin/settings/", SuperadminSettingsAPIView.as_view(), name="superadmin-settings"),
    path(
        "superadmin/requests/",
        SuperadminSubscriptionRequestsAPIView.as_view(),
        name="superadmin-requests",
    ),
    path(
        "superadmin/requests/<int:pk>/approve/",
        SuperadminApproveRequestAPIView.as_view(),
        name="superadmin-request-approve",
    ),
    path(
        "superadmin/requests/<int:pk>/reject/",
        SuperadminRejectRequestAPIView.as_view(),
        name="superadmin-request-reject",
    ),
    path(
        "superadmin/trigger-notifications/",
        SuperadminTriggerNotificationsAPIView.as_view(),
        name="superadmin-trigger-notifications",
    ),
]
