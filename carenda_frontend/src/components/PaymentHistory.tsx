"use client";

import React, { useState } from "react";
import { MessageSquare } from "lucide-react";
import { PaymentRecord } from "@/types/fleet";
import { Button } from "@/components/ui/Button";
import { cx } from "@/lib/cx";
import { formatDate, formatUSD } from "@/lib/utils";

const VISIBLE_ROWS = 3;

/** Every sum received on a contract, newest first. */
export function PaymentHistory({ history }: { history: PaymentRecord[] }) {
  const [expanded, setExpanded] = useState(false);
  if (history.length === 0) return null;

  const total = history.reduce((sum, row) => sum + parseFloat(row.amount), 0);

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
              <li key={`${row.received_at} ${row.comment}`} className="py-2.5 first:pt-0 last:pb-0">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="num">{formatDate(row.received_at)}</span>
                  <b className={cx("num", isNegative ? "text-debt" : "text-paid")}>
                    {isNegative ? "" : "+"}
                    {formatUSD(row.amount)}
                  </b>
                </div>
                <p className="mt-0.5 text-sm text-mute">
                  {row.months.length === 1
                    ? `${row.months[0].month_number}\u2011oy uchun`
                    : row.months
                        .map((m) => `${m.month_number}\u2011oy\u00a0${formatUSD(m.amount)}`)
                        .join(" · ")}
                </p>
                {row.comment && (
                  <p className="mt-0.5 flex items-start gap-1.5 text-sm text-mute">
                    <MessageSquare className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                    <span className="min-w-0 break-words">{row.comment}</span>
                  </p>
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
    </section>
  );
}
