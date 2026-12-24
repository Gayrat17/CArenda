"use client";

import React, { useState } from "react";
import { CalendarCheck, ChevronDown, MessageSquare } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Fold } from "@/components/ui/Fold";
import { cx } from "@/lib/cx";
import { formatDate, formatUSD, getLocalDateString, getPaymentStatusInfo } from "@/lib/utils";

/** What a month of a contract needs to be drawn: the arendator's and the renter's payments both have it. */
export interface ScheduleMonth {
  id: number;
  month_number: number;
  due_date: string;
  expected_amount: string;
  paid_amount: string;
  remaining_amount: string;
  status: string;
  comment?: string;
  promised_date?: string | null;
}

/** Unpaid months shown after the overdue ones: the next one and three more. */
const AHEAD = 4;
/** A closed contract has no next month, only cancelled ones. */
const CANCELLED_SHOWN = 3;

/** Calendar days from today to a date; negative when it has passed. */
export const daysUntil = (date: string) => Math.round((Date.parse(date) - Date.parse(getLocalDateString())) / 86_400_000);

export const isOpen = (month: { status: string }) => month.status !== "paid" && month.status !== "cancelled";

function Month({ month, notes }: { month: ScheduleMonth; notes: boolean }) {
  const isPaid = month.status === "paid";
  const isCancelled = month.status === "cancelled";
  const isLate = isOpen(month) && (month.status === "overdue" || daysUntil(month.due_date) < 0);
  // Only what the date and the sum do not already say
  const badge = isLate ? "overdue" : month.status === "partial" || isCancelled ? month.status : null;
  const info = badge ? getPaymentStatusInfo(badge) : null;
  const promised = notes && isOpen(month) ? month.promised_date : null;
  // Nothing remains of a cancelled month, so it shows what it was
  const sum = isPaid ? month.paid_amount : isCancelled ? month.expected_amount : month.remaining_amount;

  return (
    <li className="border-t border-line py-1.5 first:border-t-0">
      <div className="flex min-h-8 items-center justify-between gap-2">
        {/* One under the other: with a badge and a long sum there is no room beside each other on a small phone */}
        <span className="leading-tight">
          <span className="num block font-semibold">{month.month_number}&#8209;oy</span>
          <span className="num block text-[13px] text-mute">{formatDate(month.due_date)}</span>
        </span>
        <span className="flex shrink-0 items-center gap-2">
          {info && <Badge tone={info.tone}>{info.label}</Badge>}
          <b className={cx("num font-semibold", isPaid && "text-paid", isCancelled && "text-mute")}>
            {formatUSD(sum)}
          </b>
        </span>
      </div>
      {!isPaid && parseFloat(month.paid_amount) > 0 && (
        <p className="num text-right text-[13px] text-paid">{formatUSD(month.paid_amount)} to&apos;langan</p>
      )}
      {notes && month.comment && (
        <p className="mt-0.5 flex items-start gap-1.5 text-[13px] text-mute">
          <MessageSquare className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
          <span className="min-w-0 break-words">{month.comment}</span>
        </p>
      )}
      {promised && (
        <p className="mt-0.5 flex items-start gap-1.5 text-[13px] text-mute">
          <CalendarCheck className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
          <span>Va&apos;da: {formatDate(promised)}</span>
        </p>
      )}
    </li>
  );
}

/**
 * The months of a contract: the paid ones folded away, then the overdue, the next and three more;
 * the rest behind a button.
 */
export function PaymentSchedule({ payments, notes = true }: {
  payments: ScheduleMonth[];
  /** The arendator's remarks about a month; the renter's page leaves them out. */
  notes?: boolean;
}) {
  // null until pressed: the paid months are open from the start when there is nothing else
  const [pickedPaid, setPickedPaid] = useState<boolean | null>(null);
  const [showAll, setShowAll] = useState(false);

  const paid = payments.filter((p) => p.status === "paid");
  const rest = payments.filter((p) => p.status !== "paid");
  const showPaid = pickedPaid ?? rest.length === 0;
  const lastLate = rest.reduce((last, p, i) => (isOpen(p) && daysUntil(p.due_date) < 0 ? i : last), -1);
  const shown = rest.slice(0, rest.some(isOpen) ? lastLate + 1 + AHEAD : CANCELLED_SHOWN);
  const hidden = rest.slice(shown.length);
  const rows = (months: ScheduleMonth[]) => months.map((month) => <Month key={month.id} month={month} notes={notes} />);

  return (
    <div>
      {paid.length > 0 && (
        <div>
          <button
            type="button"
            aria-expanded={showPaid}
            onClick={() => setPickedPaid(!showPaid)}
            className="flex min-h-11 w-full cursor-pointer touch-manipulation items-center justify-between gap-2 font-semibold"
          >
            <span>To&apos;langan oylar ({paid.length})</span>
            <ChevronDown
              aria-hidden="true"
              className={cx("size-5 text-mute transition-transform duration-300", showPaid && "rotate-180")}
            />
          </button>
          <Fold open={showPaid}>
            <ul>{rows(paid)}</ul>
          </Fold>
        </div>
      )}

      {shown.length > 0 && <ul className={cx(paid.length > 0 && "border-t border-line")}>{rows(shown)}</ul>}
      {hidden.length > 0 && (
        <>
          <Fold open={showAll}>
            <ul className="border-t border-line">{rows(hidden)}</ul>
          </Fold>
          <Button look="ghost" wide aria-expanded={showAll} onClick={() => setShowAll((value) => !value)} className="mt-1">
            {showAll ? "Kamroq ko'rsatish" : `Yana ${hidden.length} oy`}
          </Button>
        </>
      )}
    </div>
  );
}
