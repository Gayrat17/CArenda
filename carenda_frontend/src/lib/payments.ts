import { apiFetch } from "@/lib/api";

export type PaymentProvider = "click" | "payme";

export interface OnlineTransaction {
  id: number;
  purpose: "subscription" | "rent";
  provider: PaymentProvider;
  state: "created" | "pending" | "paid" | "cancelled";
  amount: number;
  usd_amount: string | null;
  exchange_rate: string | null;
  installment: number | null;
  perform_time: string | null;
  created_at: string;
}

export interface CheckoutResponse {
  transaction: OnlineTransaction;
  checkout_url: string;
}

/** What the installment's remaining sum costs in so'm right now. */
export interface PaymentQuote {
  usd_amount: string;
  exchange_rate: string;
  amount: number;
}

export interface PaymentOptions {
  providers: PaymentProvider[];
  quote: PaymentQuote | null;
}

export interface MerchantAccount {
  provider: PaymentProvider;
  merchant_id: string;
  service_id: string;
  has_secret_key: boolean;
  test_mode: boolean;
  is_active: boolean;
  webhook_urls: { prepare_url?: string; complete_url?: string; endpoint_url?: string };
  updated_at: string;
}

export interface MerchantAccountPayload {
  provider: PaymentProvider;
  merchant_id?: string;
  service_id?: string;
  secret_key?: string;
  test_mode?: boolean;
  is_active?: boolean;
}

export const PROVIDER_LABELS: Record<PaymentProvider, string> = {
  click: "Click",
  payme: "Payme",
};

export async function getPaymentOptions(
  purpose: "subscription" | "rent",
  installmentId?: number
): Promise<PaymentOptions> {
  const query =
    purpose === "rent"
      ? `?purpose=rent&installment_id=${installmentId ?? 0}`
      : "?purpose=subscription";
  const res = await apiFetch<{ providers: PaymentProvider[]; quote?: PaymentQuote | null }>(
    `/payments/providers/${query}`,
    { forceRefresh: true }
  );
  return { providers: res.providers, quote: res.quote ?? null };
}

export function startSubscriptionCheckout(provider: PaymentProvider): Promise<CheckoutResponse> {
  return apiFetch<CheckoutResponse>("/payments/checkout/subscription/", {
    method: "POST",
    body: JSON.stringify({ provider }),
  });
}

export function startRentCheckout(
  provider: PaymentProvider,
  installmentId: number,
  amountUsd?: string
): Promise<CheckoutResponse> {
  return apiFetch<CheckoutResponse>("/payments/checkout/rent/", {
    method: "POST",
    body: JSON.stringify({
      provider,
      installment_id: installmentId,
      ...(amountUsd ? { amount_usd: amountUsd } : {}),
    }),
  });
}

export function getOnlineTransaction(id: number): Promise<OnlineTransaction> {
  return apiFetch<OnlineTransaction>(`/payments/transactions/${id}/`, { forceRefresh: true });
}

export function getMerchantAccounts(): Promise<MerchantAccount[]> {
  return apiFetch<MerchantAccount[]>("/payments/merchant-accounts/", { forceRefresh: true });
}

export function saveMerchantAccount(payload: MerchantAccountPayload): Promise<MerchantAccount> {
  return apiFetch<MerchantAccount>("/payments/merchant-accounts/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

/** Opens the Click/Payme page outside the Mini App, so the app keeps running and can poll. */
export function openCheckout(url: string): void {
  const tg = typeof window !== "undefined" ? window.Telegram?.WebApp : null;
  if (typeof tg?.openLink === "function") {
    tg.openLink(url);
  } else {
    window.open(url, "_blank");
  }
}
