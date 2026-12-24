"use client";

import React, { useState } from "react";
import { MessageSquare, Undo2 } from "lucide-react";
import { cancelPayment } from "@/lib/api";
import { PaymentRecord } from "@/types/fleet";
import { Button } from "@/components/ui/Button";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Presence } from "@/components/ui/Presence";
import { cx } from "@/lib/cx";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { formatDate, formatUSD, sumMoney } from "@/lib/utils";

const VISIBLE_ROWS = 3;

const monthName = (n: number) => `${n}\u2011oy`;

interface PaymentHistoryProps {
  contractId: number;
  history: PaymentRecord[];
  /** The renter reads the bot, so they will be told about a cancelled payment. */
  renterLinked?: boolean;
  /** Reloads the window and the page behind it. */
  onChanged: () => Promise<void>;
}

/** Every sum received on a contract, newest first. The last one can be taken back. */
export function PaymentHistory({ contractId, history, renterLinked = false, onChanged }: PaymentHistoryProps) {
  const [expanded, setExpanded] = useState(false);
  const [cancelling, setCancelling] = useState<PaymentRecord | null>(null);
  const { run, busy, error, setError } = useAction<"cancel">();
  if (history.length === 0) return null;

  const total = sumMoney(history.filter((row) => !row.cancel_note).map((row) => row.amount));

  const handleCancel = (row: PaymentRecord) =>
    void run("cancel", {
      request: async () => {
        await cancelPayment(contractId, row.id);
        await onChanged();
      },
      onDone: () => {
        setCancelling(null);
        notify("To'lov bekor qilindi", "success", "To'g'ri summani qayta kiritishingiz mumkin.");
      },
      fallback: "To'lovni bekor qilishda xatolik yuz berdi.",
    });

  return (
    <section className="mt-5">
      <div className="mb-2.5 flex items-baseline justify-between gap-3">
        <h3 className="font-semibold">To&apos;lovlar tarixi</h3>
        <span className="num text-sm text-mute">
          Jami: <b className="text-paid">{formatUSD(total)}</b>
        </span>
      </div>

      <div className="rounded-control bg-soft p-3.5">
        <ul className="divide-y divide-line">
          {(expanded ? history : history.slice(0, VISIBLE_ROWS)).map((row) => {
            // Negative: an amount corrected by hand in the admin panel
            const isNegative = parseFloat(row.amount) < 0;
            return (
              <li key={row.id} className="py-2.5 first:pt-0 last:pb-0">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="num">{formatDate(row.received_at)}</span>
                  <b
                    className={cx(
                      "num",
                      row.cancel_note ? "text-mute line-through" : isNegative ? "text-debt" : "text-paid"
                    )}
                  >
                    {isNegative || row.cancel_note ? "" : "+"}
                    {formatUSD(row.amount)}
                  </b>
                </div>
                <p className="mt-0.5 text-sm text-mute">
                  {row.months.length === 1
                    ? `${monthName(row.months[0].month_number)} uchun`
                    : row.months.map((m) => `${monthName(m.month_number)}\u00a0${formatUSD(m.amount)}`).join(" · ")}
                </p>
                {row.comment && (
                  <p className="mt-0.5 flex items-start gap-1.5 text-sm text-mute">
                    <MessageSquare className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                    <span className="min-w-0 break-words">{row.comment}</span>
                  </p>
                )}
                {row.cancel_note && (
                  <p className="mt-0.5 flex items-start gap-1.5 text-sm font-semibold">
                    <Undo2 className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                    <span className="num min-w-0">{row.cancel_note}</span>
                  </p>
                )}
                {row.can_cancel && (
                  <Button
                    look="danger"
                    size="s"
                    icon={Undo2}
                    className="mt-2"
                    onClick={() => {
                      setError(null);
                      setCancelling(row);
                    }}
                  >
                    To&apos;lovni bekor qilish
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      </div>

      {history.length > VISIBLE_ROWS && (
        <Button look="ghost" wide aria-expanded={expanded} onClick={() => setExpanded((value) => !value)} className="mt-1">
          {expanded ? "Kamroq ko'rsatish" : `Barchasini ko'rish (${history.length})`}
        </Button>
      )}

      <Presence>
        {cancelling && (
          <ConfirmSheet
            look="danger"
            title="To'lov bekor qilinsinmi?"
            text={
              <>
                <p>
                  {formatDate(cancelling.received_at)} dagi{" "}
                  <b className="num text-ink">{formatUSD(cancelling.amount)}</b> hisobdan chiqariladi va{" "}
                  {cancelling.months.map((m) => monthName(m.month_number)).join(", ")} yana to&apos;lanmagan bo&apos;ladi.
                </p>
                <p className="mt-2">
                  Yozuv tarixda «Bekor qilindi» belgisi bilan qoladi.
                  {renterLinked && " Ijarachiga botda xabar boradi."}
                </p>
              </>
            }
            confirmLabel="Ha, bekor qilish"
            cancelLabel="Yo'q, qolsin"
            busy={busy}
            error={error}
            onConfirm={() => handleCancel(cancelling)}
            onClose={() => setCancelling(null)}
          />
        )}
      </Presence>
    </section>
  );
}
