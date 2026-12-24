"use client";

import React from "react";
import { Payment } from "@/types/fleet";
import { isOpen, PaymentSchedule } from "@/components/PaymentSchedule";
import { Meter } from "@/components/ui/Meter";
import { formatUSD, sumMoney } from "@/lib/utils";

/** All months of a contract with what is paid and what is left. */
export function ScheduleSection({ payments }: { payments: Payment[] }) {
  const paid = sumMoney(payments.map((p) => p.paid_amount));
  const expected = sumMoney(payments.map((p) => p.expected_amount));

  return (
    <section className="mt-5">
      <h3 className="mb-2.5 font-semibold">To&apos;lovlar jadvali</h3>
      <div className="on-soft rounded-control bg-soft p-3.5">
        <div className="mb-2.5 flex justify-between gap-3">
          <p>
            <span className="block text-[13px] text-mute">To&apos;langan</span>
            <b className="num text-[19px] text-paid">{formatUSD(paid)}</b>
          </p>
          <p className="text-right">
            <span className="block text-[13px] text-mute">Qoldiq</span>
            <b className="num text-[19px]">{formatUSD(sumMoney(payments.map((p) => p.remaining_amount)))}</b>
          </p>
        </div>
        <Meter part={paid / (expected || 1)} />
        <div className="mt-3 border-t border-line">
          <PaymentSchedule payments={payments} />
        </div>
      </div>
      {payments.some(isOpen) && <p className="mt-2 text-sm text-mute">Oylar navbati bilan to&apos;lanadi.</p>}
    </section>
  );
}
