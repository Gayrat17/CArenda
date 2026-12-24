"use client";

import React, { useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, Loader2 } from "lucide-react";
import { clearApiCache } from "@/lib/api";
import {
  OnlineTransaction,
  PaymentProvider,
  PROVIDER_LABELS,
  getOnlineTransaction,
  getPaymentProviders,
  openCheckout,
  startRentCheckout,
  startSubscriptionCheckout,
} from "@/lib/payments";
import { formatSum } from "@/lib/utils";

const POLL_MS = 4000;
const POLL_LIMIT_MS = 15 * 60 * 1000;

const PROVIDER_STYLES: Record<PaymentProvider, string> = {
  click: "bg-[#0099ff] hover:bg-[#008ae6] text-white",
  payme: "bg-[#33cccc] hover:bg-[#2eb8b8] text-white",
};

interface OnlinePayButtonsProps {
  purpose: "subscription" | "rent";
  /** Rent only: the installment (Payment) id. */
  installmentId?: number;
  /** Rent only: pay this many USD instead of the installment's remaining sum. */
  amountUsd?: string;
  title?: string;
  /** Classes for the outer box; nothing at all is rendered when no provider is connected. */
  className?: string;
  onPaid?: (tx: OnlineTransaction) => void;
}

/**
 * Click / Payme buttons. Renders nothing when no provider is connected, so the existing
 * manual payment flow stays as it is.
 */
export function OnlinePayButtons({
  purpose,
  installmentId,
  amountUsd,
  title = "Onlayn to'lash",
  className = "",
  onPaid,
}: OnlinePayButtonsProps) {
  const [providers, setProviders] = useState<PaymentProvider[] | null>(null);
  const [busy, setBusy] = useState<PaymentProvider | null>(null);
  const [waiting, setWaiting] = useState<OnlineTransaction | null>(null);
  const [paid, setPaid] = useState<OnlineTransaction | null>(null);
  const [error, setError] = useState<string | null>(null);
  const onPaidRef = useRef(onPaid);
  useEffect(() => {
    onPaidRef.current = onPaid;
  });

  useEffect(() => {
    let alive = true;
    getPaymentProviders(purpose, installmentId)
      .then((list) => alive && setProviders(list))
      .catch(() => alive && setProviders([]));
    return () => {
      alive = false;
    };
  }, [purpose, installmentId]);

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

  if (!providers || providers.length === 0) return null;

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
        <div className="p-3 bg-emerald-50 border border-emerald-200 text-emerald-700 text-xs rounded-xl flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>
            To&apos;lov qabul qilindi: {formatSum(paid.amount)} UZS ({PROVIDER_LABELS[paid.provider]})
          </span>
        </div>
      </div>
    );
  }

  return (
    <div className={`space-y-2 ${className}`}>
      <p className="text-xs font-semibold text-slate-500">{title}</p>
      <div className="grid grid-cols-2 gap-2">
        {providers.map((p) => (
          <button
            key={p}
            type="button"
            disabled={busy !== null || waiting !== null}
            onClick={() => handlePay(p)}
            className={`h-11 rounded-xl font-bold text-sm flex items-center justify-center gap-2 transition disabled:opacity-60 ${PROVIDER_STYLES[p]}`}
          >
            {busy === p && <Loader2 className="w-4 h-4 animate-spin" />}
            {PROVIDER_LABELS[p]}
          </button>
        ))}
      </div>
      {waiting && (
        <div className="p-3 bg-blue-50 border border-blue-100 text-blue-700 text-xs rounded-xl flex items-center gap-2">
          <Loader2 className="w-4 h-4 animate-spin shrink-0" />
          <span>
            {formatSum(waiting.amount)} UZS — {PROVIDER_LABELS[waiting.provider]} sahifasida
            to&apos;lovni yakunlang. Tasdiq kelishi bilan bu yerda ko&apos;rinadi.
          </span>
        </div>
      )}
      {error && (
        <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-xs rounded-xl flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}
    </div>
  );
}
