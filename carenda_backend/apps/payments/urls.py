from django.urls import path

from . import views

urlpatterns = [
    path(
        "payments/providers/", views.PaymentProvidersAPIView.as_view(), name="payments-providers"
    ),
    path("payments/rate/", views.RateAPIView.as_view(), name="payments-rate"),
    path(
        "payments/checkout/subscription/",
        views.SubscriptionCheckoutAPIView.as_view(),
        name="payments-checkout-subscription",
    ),
    path(
        "payments/checkout/rent/",
        views.RentCheckoutAPIView.as_view(),
        name="payments-checkout-rent",
    ),
    path(
        "payments/transactions/<int:pk>/",
        views.TransactionStatusAPIView.as_view(),
        name="payments-transaction",
    ),
    path(
        "payments/merchant-accounts/",
        views.MerchantAccountsAPIView.as_view(),
        name="payments-merchant-accounts",
    ),
    # Webhooks called by Click and Payme.
    path(
        "payments/click/<uuid:public_id>/prepare/",
        views.click_prepare,
        name="payments-click-prepare",
    ),
    path(
        "payments/click/<uuid:public_id>/complete/",
        views.click_complete,
        name="payments-click-complete",
    ),
    path("payments/payme/<uuid:public_id>/", views.payme_endpoint, name="payments-payme"),
]
