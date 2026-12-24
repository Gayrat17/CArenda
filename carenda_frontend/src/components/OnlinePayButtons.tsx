"use client";

import React, { useEffect, useRef, useState } from "react";
import { clearApiCache } from "@/lib/api";
import { cx } from "@/lib/cx";
import {
  OnlineTransaction,
  PaymentOptions,
  PaymentProvider,
  PROVIDER_LABELS,
  getOnlineTransaction,
  getPaymentOptions,
  openCheckout,
  startRentCheckout,
  startSubscriptionCheckout,
} from "@/lib/payments";
import { formatSum, formatUSD } from "@/lib/utils";
import { Button } from "@/components/ui/Button";
import { Notice } from "@/components/ui/Notice";

const POLL_MS = 4000;
const POLL_LIMIT_MS = 15 * 60 * 1000;

interface OnlinePayButtonsProps {
  purpose: "subscription" | "rent";
  /** Rent only: the installment (Payment) id. */
  installmentId?: number;
  /** Rent only: pay this many USD instead of the installment's remaining sum. */
  amountUsd?: string;
  /** Changing it reloads the so'm quote, e.g. after the remaining sum changed. */
  quoteKey?: string;
  title?: string;
  /** Classes for the outer box; nothing at all is rendered when no provider is connected. */
  className?: string;
  onPaid?: (tx: OnlineTransaction) => void;
  /** Called when the list of connected providers has loaded; not called if that fails. */
  onProviders?: (providers: PaymentProvider[]) => void;
}

/**
 * Click / Payme buttons. Renders nothing when no provider is connected, so the existing
 * manual payment flow stays as it is.
 */
export function OnlinePayButtons({
  purpose,
  installmentId,
  amountUsd,
  quoteKey,
  title = "Onlayn to'lash",
  className,
  onPaid,
  onProviders,
}: OnlinePayButtonsProps) {
  const [options, setOptions] = useState<PaymentOptions | null>(null);
  const [busy, setBusy] = useState<PaymentProvider | null>(null);
  const [waiting, setWaiting] = useState<OnlineTransaction | null>(null);
  const [paid, setPaid] = useState<OnlineTransaction | null>(null);
  const [error, setError] = useState<string | null>(null);
  const onPaidRef = useRef(onPaid);
  const onProvidersRef = useRef(onProviders);
  useEffect(() => {
    onPaidRef.current = onPaid;
    onProvidersRef.current = onProviders;
  });

  useEffect(() => {
    let alive = true;
    getPaymentOptions(purpose, installmentId)
      .then((res) => {
        if (!alive) return;
        setOptions(res);
        onProvidersRef.current?.(res.providers);
      })
      .catch(() => alive && setOptions({ providers: [], quote: null }));
    return () => {
      alive = false;
    };
  }, [purpose, installmentId, quoteKey]);

  // After the checkout page is opened, watch the order until Click/Payme confirm it.
  useEffect(() => {
    if (!waiting) return;
    const startedAt = Date.now();
    const timer = window.setInterval(async () => {
      if (Date.now() - startedAt > POLL_LIMIT_MS) {
        window.clearInterval(timer);
        setWaiting(null);
        return;
      }
      try {
        const tx = await getOnlineTransaction(waiting.id);
        if (tx.state === "paid") {
          window.clearInterval(timer);
          clearApiCache();
          setWaiting(null);
          setPaid(tx);
          onPaidRef.current?.(tx);
        } else if (tx.state === "cancelled") {
          window.clearInterval(timer);
          setWaiting(null);
          setError("To'lov bekor qilindi yoki amalga oshmadi.");
        }
      } catch {
        // a network blip; try again on the next tick
      }
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [waiting]);

  if (!options || options.providers.length === 0) return null;
  const { providers } = options;
  const quote = purpose === "rent" && !amountUsd ? options.quote : null;

  const handlePay = async (provider: PaymentProvider) => {
    setBusy(provider);
    setError(null);
    setPaid(null);
    try {
      const res =
        purpose === "subscription"
          ? await startSubscriptionCheckout(provider)
          : await startRentCheckout(provider, installmentId as number, amountUsd);
      openCheckout(res.checkout_url);
      setWaiting(res.transaction);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "To'lovni boshlab bo'lmadi.");
    } finally {
      setBusy(null);
    }
  };

  if (paid) {
    return (
      <div className={className}>
        <Notice tone="paid" title="To'lov qabul qilindi" reveal>
          {formatSum(paid.amount)} so&apos;m, {PROVIDER_LABELS[paid.provider]} orqali
        </Notice>
      </div>
    );
  }

  return (
    <div className={cx("space-y-2.5", className)}>
      <p className="text-sm font-semibold">{title}</p>
      {quote && (
        <div>
          <p className="num text-[25px] leading-tight font-bold tracking-[-.02em]">{formatSum(quote.amount)} so&apos;m</p>
          <p className="mt-0.5 text-sm text-mute">
            <span className="num">{formatUSD(quote.usd_amount)}</span>, kurs:{" "}
            <span className="num">1 $ = {formatSum(quote.exchange_rate)} so&apos;m</span>
          </p>
        </div>
      )}
      <div className={cx("grid gap-2", providers.length > 1 && "grid-cols-2")}>
        {providers.map((p) => (
          <Button
            key={p}
            size="l"
            look="main"
            state={busy === p ? "busy" : undefined}
            disabled={(busy !== null && busy !== p) || waiting !== null}
            onClick={() => handlePay(p)}
          >
            {providers.length > 1 ? PROVIDER_LABELS[p] : `${PROVIDER_LABELS[p]} orqali to'lash`}
          </Button>
        ))}
      </div>
      {waiting && (
        <Notice tone="brand" title={`${PROVIDER_LABELS[waiting.provider]} sahifasida to'lovni yakunlang`}>
          <span className="num">{formatSum(waiting.amount)} so&apos;m</span>. To&apos;lov tasdiqlangach, shu yerda ko&apos;rinadi.
        </Notice>
      )}
      {error && <Notice tone="debt">{error}</Notice>}
    </div>
  );
}
