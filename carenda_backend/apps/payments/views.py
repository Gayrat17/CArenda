import json
import logging

from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.permissions import IsArendatorOnly, IsOnboarded

from . import click, payme, services
from .models import MerchantAccount, Provider, Transaction
from .rates import RateUnavailable, get_usd_uzs_rate
from .serializers import (
    CheckoutRentSerializer,
    CheckoutSubscriptionSerializer,
    MerchantAccountSerializer,
    TransactionSerializer,
)

logger = logging.getLogger(__name__)


def _checkout_response(tx: Transaction) -> Response:
    return Response(
        {
            "transaction": TransactionSerializer(tx).data,
            "checkout_url": services.checkout_url(tx),
        },
        status=status.HTTP_201_CREATED,
    )


class PaymentProvidersAPIView(APIView):
    """
    GET /api/v1/payments/providers/?purpose=subscription
    GET /api/v1/payments/providers/?purpose=rent&installment_id=<id>
    Which online providers can take this payment right now, and for rent what it costs in so'm.
    """

    permission_classes = [IsAuthenticated, IsOnboarded]

    def get(self, request):
        if request.query_params.get("purpose") == "rent":
            try:
                installment = services.renter_installment(
                    request.user, int(request.query_params.get("installment_id", 0))
                )
            except (ValueError, services.CheckoutError):
                return Response({"providers": [], "quote": None})
            providers = services.available_providers(installment.contract.owner)
            quote = services.rent_quote(installment) if providers else None
            return Response({"providers": providers, "quote": quote})
        return Response({"providers": services.available_providers(None)})


class RateAPIView(APIView):
    """GET /api/v1/payments/rate/: so'm for a dollar, to enter a payment that came in so'm."""

    permission_classes = [IsAuthenticated, IsOnboarded, IsArendatorOnly]

    def get(self, request):
        try:
            rate = get_usd_uzs_rate()
        except RateUnavailable as e:
            return Response({"detail": str(e)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"usd_uzs": f"{rate:.2f}"})


class SubscriptionCheckoutAPIView(APIView):
    """POST /api/v1/payments/checkout/subscription/ {provider} -> checkout_url."""

    permission_classes = [IsAuthenticated, IsOnboarded, IsArendatorOnly]

    def post(self, request):
        ser = CheckoutSubscriptionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            tx = services.create_subscription_checkout(
                user=request.user, provider=ser.validated_data["provider"]
            )
        except services.CheckoutError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return _checkout_response(tx)


class RentCheckoutAPIView(APIView):
    """POST /api/v1/payments/checkout/rent/ {provider, installment_id, amount_usd?}."""

    permission_classes = [IsAuthenticated, IsOnboarded]

    def post(self, request):
        ser = CheckoutRentSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        try:
            tx = services.create_rent_checkout(
                user=request.user,
                provider=data["provider"],
                installment_id=data["installment_id"],
                usd_amount=data.get("amount_usd"),
            )
        except (services.CheckoutError, RateUnavailable) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return _checkout_response(tx)


class TransactionStatusAPIView(APIView):
    """GET /api/v1/payments/transactions/<id>/ — the payer's own order only."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk: int):
        tx = get_object_or_404(Transaction, pk=pk, user=request.user)
        return Response(TransactionSerializer(tx).data)


class MerchantAccountsAPIView(APIView):
    """
    GET  /api/v1/payments/merchant-accounts/  — the arendator's Click/Payme settings
    POST /api/v1/payments/merchant-accounts/  — create or update one provider's settings
    The secret key is write-only and never returned.
    """

    permission_classes = [IsAuthenticated, IsOnboarded, IsArendatorOnly]

    def get(self, request):
        accounts = MerchantAccount.objects.filter(owner=request.user).order_by("provider")
        return Response(MerchantAccountSerializer(accounts, many=True).data)

    def post(self, request):
        provider = request.data.get("provider")
        if provider not in Provider.values:
            return Response(
                {"provider": "click yoki payme bo'lishi kerak."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        instance = MerchantAccount.objects.filter(owner=request.user, provider=provider).first()
        ser = MerchantAccountSerializer(instance, data=request.data, partial=bool(instance))
        ser.is_valid(raise_exception=True)
        account = ser.save(owner=request.user)
        return Response(
            MerchantAccountSerializer(account).data,
            status=status.HTTP_200_OK if instance else status.HTTP_201_CREATED,
        )


# --- Provider webhooks: no user auth, verified by signature / Basic auth -------------------


def _merchant(public_id, provider) -> MerchantAccount:
    merchant = MerchantAccount.objects.filter(
        public_id=public_id, provider=provider, is_active=True
    ).first()
    if not merchant:
        raise Http404
    return merchant


@csrf_exempt
@require_POST
def click_prepare(request, public_id):
    merchant = _merchant(public_id, Provider.CLICK)
    return JsonResponse(click.handle(merchant, request.POST.dict(), click.PREPARE))


@csrf_exempt
@require_POST
def click_complete(request, public_id):
    merchant = _merchant(public_id, Provider.CLICK)
    return JsonResponse(click.handle(merchant, request.POST.dict(), click.COMPLETE))


@csrf_exempt
@require_POST
def payme_endpoint(request, public_id):
    merchant = _merchant(public_id, Provider.PAYME)
    try:
        body = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        body = None
    return JsonResponse(payme.handle(merchant, request.headers.get("Authorization", ""), body))
