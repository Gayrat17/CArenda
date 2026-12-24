"use client";

import React from "react";
import { Button } from "@/components/ui/Button";
import { Fact, Facts } from "@/components/ui/Facts";
import { DateInput, Field, Input, InputWithSign, useField } from "@/components/ui/Field";
import { formatMoneyInput, formatPercent, formatUSD, parseMoneyValue, parsePercent } from "@/lib/utils";
import { ContractTermsPayload } from "@/types/fleet";

/** The terms of a contract as they are typed. */
export interface TermsDraft {
  carPrice: string;
  initialPayment: string;
  annualPercent: string;
  monthsCount: number;
  startDate: string;
  paymentDay: string;
}

const MONTH_CHOICES = [6, 12, 24, 36];

/** The terms ready for the server, or what is wrong with them. */
export function readTerms(draft: TermsDraft): { terms: ContractTermsPayload; error: null } | { terms: null; error: string } {
  const wrong = (error: string) => ({ terms: null, error });
  const price = parseMoneyValue(draft.carPrice);
  const initial = parseMoneyValue(draft.initialPayment);
  const percent = parsePercent(draft.annualPercent);
  const day = Number(draft.paymentDay);

  if (price <= 0) return wrong("Mashina narxi kiritilishi shart (0 dan katta bo'lishi kerak).");
  if (initial >= price) return wrong("Boshlang'ich to'lov mashina narxidan kam bo'lishi kerak.");
  if (percent === null) return wrong("Yillik ustamani 0 dan 100 gacha son bilan kiriting.");
  if (!Number.isInteger(day) || day < 1 || day > 31) return wrong("To'lov kunini 1 dan 31 gacha kiriting.");
  if (!draft.startDate) return wrong("Shartnoma boshlanish sanasini tanlang.");
  return {
    error: null,
    terms: {
      car_price: price,
      initial_payment: initial,
      annual_percent: percent,
      months_count: draft.monthsCount,
      payment_day: day,
      start_date: draft.startDate,
    },
  };
}

function MonthsSlider({ value, onChange }: { value: number; onChange: (months: number) => void }) {
  return (
    <input
      {...useField()}
      type="range"
      min="1"
      max="60"
      value={value}
      onChange={(e) => onChange(parseInt(e.target.value))}
      className="mt-2 block h-9 w-full cursor-pointer accent-brand"
    />
  );
}

interface TermsFieldsProps {
  draft: TermsDraft;
  onChange: (change: Partial<TermsDraft>) => void;
}

/** The fields of the terms, for a new contract and for one that is being corrected. */
export function TermsFields({ draft, onChange }: TermsFieldsProps) {
  // The renter usually pays on the day the contract started
  const handleStartDate = (startDate: string) => {
    const day = Number(startDate.split("-")[2]);
    onChange(day ? { startDate, paymentDay: String(day) } : { startDate });
  };

  return (
    <div className="space-y-3">
      <Field label="Mashina narxi">
        <InputWithSign
          before="$"
          type="text"
          inputMode="decimal"
          value={draft.carPrice}
          onChange={(e) => onChange({ carPrice: formatMoneyInput(e.target.value) })}
          className="num"
        />
      </Field>

      <Field label="Boshlang'ich to'lov (ixtiyoriy)">
        <InputWithSign
          before="$"
          type="text"
          inputMode="decimal"
          value={draft.initialPayment}
          onChange={(e) => onChange({ initialPayment: formatMoneyInput(e.target.value) })}
          className="num"
        />
      </Field>

      <div className="grid grid-cols-2 items-start gap-2">
        <Field label="Yillik ustama">
          <InputWithSign
            after="%"
            type="text"
            inputMode="decimal"
            maxLength={5}
            value={draft.annualPercent}
            onChange={(e) => onChange({ annualPercent: e.target.value })}
            className="num"
          />
        </Field>
        <Field label="To'lov kuni" hint="har oyning shu kuni">
          <Input
            type="text"
            inputMode="numeric"
            maxLength={2}
            value={draft.paymentDay}
            onChange={(e) => onChange({ paymentDay: e.target.value })}
            className="num"
          />
        </Field>
      </div>

      <Field label="Muddati">
        <p className="num mb-2 text-[25px] leading-none font-bold">{draft.monthsCount} oy</p>
        <div role="group" aria-label="Tez tanlash" className="grid grid-cols-4 gap-2">
          {MONTH_CHOICES.map((months) => (
            <Button
              key={months}
              size="s"
              look={draft.monthsCount === months ? "second" : "soft"}
              aria-pressed={draft.monthsCount === months}
              onClick={() => onChange({ monthsCount: months })}
              className="num px-1!"
            >
              {months} oy
            </Button>
          ))}
        </div>
        <MonthsSlider value={draft.monthsCount} onChange={(monthsCount) => onChange({ monthsCount })} />
      </Field>

      <Field label="Boshlanish sanasi">
        <DateInput value={draft.startDate} onChange={handleStartDate} />
      </Field>
    </div>
  );
}

/** What the terms make, while they are being typed. The server counts the final sums. */
export function TermsTotals({ draft }: { draft: TermsDraft }) {
  const percent = parsePercent(draft.annualPercent) ?? 0;
  const principal = Math.max(0, parseMoneyValue(draft.carPrice) - parseMoneyValue(draft.initialPayment));
  const markup = principal * (percent / 100) * (draft.monthsCount / 12);

  return (
    <>
      <p className="text-sm text-mute">Har oylik to&apos;lov</p>
      <p className="num mt-0.5 text-[34px] leading-[1.15] font-bold tracking-[-.02em]">
        {formatUSD((principal + markup) / draft.monthsCount)}
      </p>
      <p className="text-sm text-mute">{draft.monthsCount} oy davomida</p>
      <Facts className="mt-3 border-t border-line pt-3">
        <Fact label="Qolgan qarz">{formatUSD(principal)}</Fact>
        <Fact label={`Yillik ustama (${formatPercent(percent)}%)`}>+{formatUSD(markup)}</Fact>
        <Fact label="Jami to'lanadi" strong>
          {formatUSD(principal + markup)}
        </Fact>
      </Facts>
    </>
  );
}
