"use client";

import React from "react";
import { CalendarCheck, CheckCircle2, MessageSquare } from "lucide-react";
import { Payment } from "@/types/fleet";
import { DueBadge } from "@/components/DueBadge";
import { daysUntil, isOpen } from "@/components/PaymentSchedule";
import { Button } from "@/components/ui/Button";
import { cx } from "@/lib/cx";
import { formatDate, formatUSD, sumMoney } from "@/lib/utils";

interface NextPaymentProps {
  payments: Payment[];
  onPay: (payment: Payment) => void;
  /** Ends a contract that is paid in full. */
  onFinish: () => void;
}

/** The oldest month that can take a payment, with the button for it. */
export function NextPayment({ payments, onPay, onFinish }: NextPaymentProps) {
  // A month is locked while any earlier one is not yet paid
  const next = [...payments]
    .sort((a, b) => a.month_number - b.month_number)
    .find(
      (p) =>
        (p.status === "pending" || p.status === "partial" || p.status === "overdue") &&
        !payments.some((prev) => prev.month_number < p.month_number && prev.status !== "paid")
    );

  if (!next) {
    if (payments.length === 0 || payments.some(isOpen)) return null;
    return (
      <section className="mt-5 rounded-control bg-paid-soft p-3.5">
        <p className="flex items-center gap-2 font-semibold text-paid">
          <CheckCircle2 className="size-5 shrink-0" aria-hidden="true" />
          Barcha oylar to&apos;langan
        </p>
        <p className="mt-1 text-sm">Endi shartnomani yakunlang, u yopilganlar ro&apos;yxatiga o&apos;tadi.</p>
        <Button look="main" size="l" wide className="mt-3" onClick={onFinish}>
          Shartnomani yakunlash
        </Button>
      </section>
    );
  }

  const days = daysUntil(next.due_date);
  const overdue = payments.filter((p) => isOpen(p) && daysUntil(p.due_date) < 0);
  const promisedIn = next.promised_date ? daysUntil(next.promised_date) : null;
  const isBroken = promisedIn !== null && promisedIn < 0;

  return (
    <section className="on-soft mt-5 rounded-control bg-soft p-3.5">
      <h3 className="text-sm text-mute">Navbatdagi to&apos;lov</h3>
      <p className={cx("num text-[30px] leading-[1.2] font-bold tracking-[-.02em]", days < 0 && "text-debt")}>
        {formatUSD(next.remaining_amount)}
      </p>
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <span className="num text-sm">
          {next.month_number}&#8209;oy · {formatDate(next.due_date)}
        </span>
        <DueBadge days={days} />
      </div>
      {parseFloat(next.paid_amount) > 0 && (
        <p className="mt-1.5 text-sm text-mute">
          {formatUSD(next.expected_amount)} dan {formatUSD(next.paid_amount)} to&apos;langan
        </p>
      )}

      {(next.comment || next.promised_date) && (
        <div className="mt-3 grid gap-[7px] border-t border-line pt-2.5 text-sm leading-[1.35]">
          {next.comment && (
            <p className="grid grid-cols-[17px_minmax(0,1fr)] gap-[9px]">
              <MessageSquare className="mt-px size-[17px] text-mute" aria-hidden="true" />
              <span className="break-words">{next.comment}</span>
            </p>
          )}
          {next.promised_date && (
            <p
              className={cx("grid grid-cols-[17px_minmax(0,1fr)] gap-[9px]", isBroken && "font-semibold text-debt-ink")}
            >
              <CalendarCheck className={cx("mt-px size-[17px]", !isBroken && "text-mute")} aria-hidden="true" />
              <span>
                {isBroken ? (
                  `Va'da qilingan sana o'tdi: ${formatDate(next.promised_date)}`
                ) : promisedIn === 0 ? (
                  `Va'da: bugun (${formatDate(next.promised_date)})`
                ) : (
                  <>
                    Va&apos;da: {formatDate(next.promised_date)} <span className="text-mute">({promisedIn} kun qoldi)</span>
                  </>
                )}
              </span>
            </p>
          )}
        </div>
      )}

      {overdue.length > 1 && (
        <p className="mt-3 text-sm font-semibold text-debt">
          Muddati o&apos;tgan jami: {formatUSD(sumMoney(overdue.map((p) => p.remaining_amount)))} ({overdue.length} oy)
        </p>
      )}
      <Button look="main" size="l" wide className="mt-3" onClick={() => onPay(next)}>
        To&apos;lov qabul qilish
      </Button>
    </section>
  );
}
