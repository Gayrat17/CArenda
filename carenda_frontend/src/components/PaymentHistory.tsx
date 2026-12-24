"use client";

import React, { useState } from "react";
import { History, MessageSquare } from "lucide-react";
import { PaymentRecord } from "@/types/fleet";
import { formatDate, formatUSD } from "@/lib/utils";

const VISIBLE_ROWS = 3;

/** Every sum received on a contract, newest first. */
export function PaymentHistory({ history }: { history: PaymentRecord[] }) {
  const [expanded, setExpanded] = useState(false);
  if (history.length === 0) return null;

  const total = history.reduce((sum, row) => sum + parseFloat(row.amount), 0);

  return (
    <div className="space-y-2.5 pt-1">
      <div className="flex items-center justify-between gap-2">
        <h4 className="font-bold text-slate-900 text-sm flex items-center gap-1.5">
          <History className="w-4 h-4 text-slate-500" />
          To&apos;lovlar tarixi ({history.length})
        </h4>
        <span className="text-xs text-slate-500 whitespace-nowrap">
          Jami: <span className="font-bold text-emerald-600">{formatUSD(total)}</span>
        </span>
      </div>

      <ul className="bg-white border border-slate-200/80 rounded-2xl shadow-2xs divide-y divide-slate-100 text-xs">
        {(expanded ? history : history.slice(0, VISIBLE_ROWS)).map((row) => {
          // Negative: an amount corrected by hand in the admin panel
          const isNegative = parseFloat(row.amount) < 0;
          return (
            <li key={`${row.received_at} ${row.comment}`} className="px-3.5 py-2.5 space-y-1">
              <div className="flex items-baseline justify-between gap-2">
                <span className="font-semibold text-slate-900">{formatDate(row.received_at)}</span>
                <span className={`font-bold ${isNegative ? "text-rose-600" : "text-emerald-600"}`}>
                  {isNegative ? "" : "+"}
                  {formatUSD(row.amount)}
                </span>
              </div>
              <p className="text-[12px] text-slate-500">
                {row.months.length === 1
                  ? `${row.months[0].month_number}\u2011oy uchun`
                  : row.months
                      .map((m) => `${m.month_number}\u2011oy\u00a0${formatUSD(m.amount)}`)
                      .join(" · ")}
              </p>
              {row.comment && (
                <p className="flex items-start gap-1.5 text-[12px] text-slate-600">
                  <MessageSquare className="w-3 h-3 text-slate-400 shrink-0 mt-0.5" />
                  <span className="min-w-0 break-words leading-tight">{row.comment}</span>
                </p>
              )}
            </li>
          );
        })}
      </ul>

      {history.length > VISIBLE_ROWS && (
        <button
          type="button"
          onClick={() => setExpanded((value) => !value)}
          aria-expanded={expanded}
          className="w-full py-2.5 bg-white hover:bg-slate-50 text-blue-600 border border-slate-200/90 rounded-2xl text-xs font-semibold shadow-2xs transition cursor-pointer"
        >
          {expanded ? "Kamroq ko'rsatish" : `Barchasini ko'rish (${history.length})`}
        </button>
      )}
    </div>
  );
}
