"use client";

import React, { useEffect, useState } from "react";
import { CalendarClock } from "lucide-react";
import { getContract, getUsdRate, postponePayment, recordPayment, setPromisedDate } from "@/lib/api";
import { cx } from "@/lib/cx";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import {
  formatDate,
  formatMoneyInput,
  formatSum,
  formatUSD,
  getLocalDateString,
  openMonths,
  parseMoneyValue,
  spreadPayment,
  sumMoney,
} from "@/lib/utils";
import { OverdueInstallment, Payment } from "@/types/fleet";
import { RentLine } from "@/components/RentLine";
import { Button } from "@/components/ui/Button";
import { DateInput, Field, Input } from "@/components/ui/Field";
import { Fold } from "@/components/ui/Fold";
import { Meter } from "@/components/ui/Meter";
import { Notice } from "@/components/ui/Notice";
import { Sheet } from "@/components/ui/Sheet";
import { Tabs } from "@/components/ui/Tabs";

export interface PaymentTarget {
  id: number;
  /** All months of the contract; without it they are loaded by `contract_id`. */
  schedule?: Payment[];
  /** The day the contract started: no monthly payment can be older. */
  start_date?: string;
  contract_id?: number;
  /** The overdue months, oldest first: known before the schedule has loaded. */
  installments?: OverdueInstallment[];
  month_number?: number;
  due_date: string;
  expected_amount: string;
  paid_amount: string;
  remaining_amount: string;
  car_name?: string;
  plate_number?: string;
  driver_name?: string;
  comment?: string;
  is_postponed?: boolean;
  promised_date?: string | null;
}

interface PaymentModalProps {
  payment: PaymentTarget;
  onClose: () => void;
  /** Called as the window closes; without `change` only the promised date was saved. */
  onSuccess: (change?: "paid" | "postponed") => void;
}

type Month = Pick<PaymentTarget, "id" | "month_number" | "due_date" | "remaining_amount">;

// Longer lists end with one line for the remaining months.
const MAX_ROWS = 5;

/** The months that are owed or get a part of the money, shown before it is saved. */
function MonthRows({ months, shares, isEmpty }: { months: Month[]; shares: number[]; isEmpty: boolean }) {
  const shown = months.length > MAX_ROWS ? months.slice(0, MAX_ROWS - 1) : months;
  const others = months.slice(shown.length);
  const rows = shown.map((month, i) => ({
    key: month.id,
    label: formatDate(month.due_date),
    owed: Number(month.remaining_amount),
    gets: shares[i] ?? 0,
  }));
  if (others.length > 0) {
    rows.push({
      key: 0,
      label: `yana ${others.length} oy`,
      owed: sumMoney(others.map((month) => month.remaining_amount)),
      gets: sumMoney(shares.slice(shown.length)),
    });
  }

  return (
    <ul className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-2.5">
      {rows.map(({ key, label, owed, gets }) => (
        <li key={key} className="contents">
          <span className="num leading-7">{label}</span>
          <Meter part={gets / owed} />
          <b
            className={cx(
              "num text-right font-semibold transition-colors duration-200",
              gets >= owed ? "text-paid" : !gets && !isEmpty && "text-mute"
            )}
          >
            {formatUSD(gets || owed)}
          </b>
        </li>
      ))}
    </ul>
  );
}

type Currency = "usd" | "uzs";

/** The biggest thing in the window: the sum, with the sign of its currency. */
function AmountInput({ currency, value, onChange }: { currency: Currency; value: string; onChange: (value: string) => void }) {
  const isUsd = currency === "usd";
  const sign = (
    <span className={cx("text-mute transition-colors duration-200 group-focus-within:text-brand-ink", !isUsd && "text-[22px]")}>
      {isUsd ? "$" : "so'm"}
    </span>
  );
  return (
    <label
      className={cx(
        "group num flex cursor-text items-baseline justify-center pt-2 pb-2.5 leading-[1.1] font-bold tracking-[-.03em]",
        isUsd ? "gap-[3px] text-[46px]" : "gap-2 text-[38px]"
      )}
    >
      {isUsd && sign}
      {/* The hidden text keeps the field as wide as what is typed in it */}
      <span className="inline-grid max-w-[80%]">
        <span aria-hidden="true" className="invisible overflow-hidden pr-0.5 whitespace-pre [grid-area:1/1]">
          {value || (isUsd ? "0.00" : "0")}
        </span>
        <input
          data-big
          type="text"
          inputMode={isUsd ? "decimal" : "numeric"}
          enterKeyHint="done"
          autoComplete="off"
          aria-label={isUsd ? "To'lov summasi, dollarda" : "To'lov summasi, so'mda"}
          placeholder={isUsd ? "0.00" : "0"}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="w-0 min-w-full bg-transparent tracking-[inherit] outline-none [grid-area:1/1] placeholder:text-[color-mix(in_srgb,var(--mute)_45%,var(--card))] placeholder:opacity-100"
        />
      </span>
      {!isUsd && sign}
    </label>
  );
}

export function PaymentModal({ payment, onClose, onSuccess }: PaymentModalProps) {
  const [schedule, setSchedule] = useState(payment.schedule);
  const [startDate, setStartDate] = useState(payment.start_date);
  const [currency, setCurrency] = useState<Currency>("usd");
  const [amount, setAmount] = useState("");
  // So'm for a dollar: today's, and the one that counts, because the two may have agreed on another
  const [todayRate, setTodayRate] = useState("");
  const [rateFailed, setRateFailed] = useState(false);
  const [rate, setRate] = useState("");
  const [receivedOn, setReceivedOn] = useState(() => getLocalDateString());
  const [comment, setComment] = useState(payment.comment || "");
  const [promised, setPromised] = useState(payment.promised_date || "");
  const [asksToPostpone, setAsksToPostpone] = useState(false);
  const { run, stateOf, busy, error } = useAction<"pay" | "date" | "postpone">();

  const contractId = payment.contract_id;
  useEffect(() => {
    if (schedule || !contractId) return;
    let cancelled = false;
    // Without the schedule the window still works: the server checks the sum anyway
    getContract(contractId)
      .then((contract) => {
        if (cancelled) return;
        setSchedule(contract.payments);
        setStartDate(contract.start_date);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [schedule, contractId]);

  const today = getLocalDateString();
  const isOverdue = payment.due_date < today;

  // What is owed now, and with the schedule also the months the money can go on to
  const months = schedule ? openMonths(schedule, payment.id) : null;
  const owed: Month[] = !isOverdue
    ? [payment]
    : (months?.filter((month) => month.due_date < today) ?? payment.installments ?? [payment]);
  const owedTotal = sumMoney(owed.map((month) => month.remaining_amount));
  const max = months && sumMoney(months.map((month) => month.remaining_amount));

  const isUzs = currency === "uzs";
  const rateValue = parseMoneyValue(rate);
  const typed = parseMoneyValue(amount);
  // What is booked: the contract is in dollars
  const sum = !isUzs ? typed : rateValue > 0 ? Math.round((typed / rateValue) * 100) / 100 : 0;
  const isTooMuch = max !== null && sum > max;
  const shares = spreadPayment(sum, months ?? owed);
  const paidMonths = shares.filter((share) => share > 0).length;
  const left = sumMoney([owedTotal, -sum]);

  const promiseChanged = isOverdue && promised !== (payment.promised_date || "");
  const isPromisePast = promiseChanged && promised !== "" && promised < today;
  const savesDateOnly = sum === 0 && promiseChanged;
  const isCommentNew = comment.trim() !== (payment.comment || "").trim();
  const dayError =
    receivedOn > today
      ? "Sana bugundan keyin bo'lmasin."
      : startDate && receivedOn && receivedOn < startDate && receivedOn !== today
        ? `Shartnoma ${formatDate(startDate)} da boshlangan.`
        : null;
  const canSubmit =
    !isTooMuch && !isPromisePast && !asksToPostpone && ((sum > 0 && !dayError) || savesDateOnly);

  const alreadyPostponed = payment.is_postponed || payment.comment?.includes("[1 oyga surildi]");
  // The note is already there: sent again, it would be written twice
  const postponeNote = isCommentNew ? comment.trim() : "";

  const changeAmount = (value: string) => {
    // There are no smaller parts of a so'm
    setAmount(formatMoneyInput(isUzs ? value.replace(/\D/g, "") : value));
    setAsksToPostpone(false);
  };

  const changeCurrency = (next: Currency) => {
    setCurrency(next);
    setAmount("");
    if (next === "usd" || todayRate) return;
    setRateFailed(false);
    getUsdRate()
      .then((value) => {
        const found = formatMoneyInput(value);
        setTodayRate(found);
        // One typed meanwhile stays
        setRate((current) => current || found);
      })
      .catch(() => setRateFailed(true));
  };

  /** Fills in a sum of the contract; in so'm rounded up, so that it makes that sum in full. */
  const pick = (usd: number) => changeAmount(isUzs ? String(Math.ceil(usd * rateValue)) : usd.toFixed(2));

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!canSubmit) return;
    if (savesDateOnly) {
      void run("date", {
        request: () => setPromisedDate(payment.id, promised || null),
        onDone: () => {
          onSuccess();
          onClose();
          notify("Sana saqlandi", "success", promised ? formatDate(promised) : "Va'da qilingan sana olib tashlandi");
        },
        fallback: "Sanani saqlashda xatolik yuz berdi.",
      });
      return;
    }
    void run("pay", {
      request: () =>
        recordPayment(payment.id, {
          amount: sum,
          comment: comment.trim(),
          ...(isUzs ? { amount_uzs: typed, exchange_rate: rateValue } : {}),
          ...(receivedOn && receivedOn !== today ? { received_on: receivedOn } : {}),
          ...(promiseChanged ? { promised_date: promised || null } : {}),
        }),
      onDone: () => {
        onSuccess("paid");
        onClose();
        notify("To'lov qabul qilindi", "success", [payment.driver_name, formatUSD(sum)].filter(Boolean).join(", "));
      },
      fallback: "To'lovni qabul qilishda xatolik yuz berdi.",
    });
  };

  const handlePostpone = () =>
    void run("postpone", {
      request: () => postponePayment(payment.id, postponeNote),
      onDone: () => {
        onSuccess("postponed");
        onClose();
        notify("To'lov 1 oyga surildi", "success", payment.driver_name);
      },
      fallback: "To'lovni surishda xatolik yuz berdi.",
    });

  const paidBefore = parseFloat(payment.paid_amount) || 0;
  let says: string;
  if (isTooMuch) {
    says = `Shartnoma qoldig'idan ko'p: ko'pi bilan ${formatUSD(max)}`;
  } else if (sum === 0) {
    says =
      owed.length === 1 && paidBefore > 0
        ? `${formatUSD(payment.expected_amount)} dan ${formatUSD(paidBefore)} to'langan`
        : `Jami ${formatUSD(owedTotal)}`;
  } else if (left > 0) {
    says = `Yana ${formatUSD(left)} qoladi`;
  } else {
    const subject = isOverdue ? "Qarz" : "To'lov";
    says =
      left === 0
        ? `${subject} to'liq yopiladi`
        : `${subject} yopiladi, ${formatUSD(-left)} keyingi ${paidMonths > owed.length + 1 ? "oylarga" : "oyga"} o'tadi`;
  }

  const picks: [string, number][] =
    owed.length > 1
      ? [
          ["Hammasi", owedTotal],
          ["1 oylik", Number(owed[0].remaining_amount)],
        ]
      : [["To'liq", owedTotal], ...(owedTotal > 100 ? [["Yarmi", owedTotal / 2] as [string, number]] : [])];

  return (
    <Sheet
      title="To'lov qabul qilish"
      subtitle={<RentLine renter={payment.driver_name} car={payment.car_name} plate={payment.plate_number} />}
      busy={busy}
      guarded={amount !== "" || isCommentNew || promiseChanged || receivedOn !== today}
      onClose={onClose}
      onSubmit={handleSubmit}
      footer={
        <>
          {error && (
            <Notice tone="debt" className="mb-2.5">
              {error}
            </Notice>
          )}
          <Button
            type="submit"
            look="main"
            size="l"
            wide
            state={stateOf("pay") ?? stateOf("date")}
            doneLabel={savesDateOnly ? "Saqlandi" : "Qabul qilindi"}
            disabled={!canSubmit}
          >
            {sum > 0 && !isTooMuch ? (
              <span>
                Qabul qilish: <span className="num">{formatUSD(sum)}</span>
              </span>
            ) : savesDateOnly ? (
              "Sanani saqlash"
            ) : (
              "Summani kiriting"
            )}
          </Button>
        </>
      }
    >
      <Tabs<Currency>
        label="Pul birligi"
        value={currency}
        onChange={changeCurrency}
        items={[
          { id: "usd", label: "Dollar" },
          { id: "uzs", label: "So'm" },
        ]}
        className="mx-auto mb-1 w-44"
      />

      <AmountInput key={currency} currency={currency} value={amount} onChange={changeAmount} />

      {isUzs && (
        <div className="mb-3 animate-rise text-center">
          <p aria-live="polite" className="num text-[19px] font-bold">
            = {formatUSD(sum)}
          </p>
          <label className="mt-2 inline-flex items-center gap-2 text-sm">
            <span>1 $ =</span>
            <Input
              type="text"
              inputMode="decimal"
              autoComplete="off"
              aria-label="Kurs: 1 dollar necha so'm"
              value={rate}
              onChange={(e) => setRate(formatMoneyInput(e.target.value))}
              className="num h-10! w-28! px-2! text-center"
            />
            <span>so&apos;m</span>
          </label>
          <p className="mt-1.5 text-[13px] leading-snug text-mute">
            {rateFailed
              ? "Bugungi kursni yuklab bo'lmadi, qo'lda kiriting."
              : !todayRate
                ? "Bugungi kurs yuklanmoqda..."
                : rate === todayRate
                  ? "Bugungi kurs. Boshqacha kelishgan bo'lsangiz, o'zgartiring."
                  : `Bugungi kurs: ${todayRate} so'm`}
          </p>
        </div>
      )}

      {(!isUzs || rateValue > 0) && (
        <div className="flex flex-wrap justify-center gap-2">
          {picks.map(([label, value]) => (
            <Button key={label} size="s" onClick={() => pick(value)}>
              <span>
                {label} <span className="num">{isUzs ? formatSum(Math.ceil(value * rateValue)) : formatUSD(value)}</span>
              </span>
            </Button>
          ))}
        </div>
      )}

      <div className="mt-4 rounded-control bg-soft px-3.5 py-3 text-sm">
        <MonthRows
          months={(months ?? owed).slice(0, Math.max(owed.length, paidMonths))}
          shares={shares}
          isEmpty={sum === 0}
        />
        <p aria-live="polite" className={cx("mt-1.5 font-semibold", isTooMuch && "text-debt-ink")}>
          {says}
        </p>
      </div>

      <Field label="Pul olingan sana" className="mt-3.5" error={dayError}>
        <DateInput value={receivedOn} max={today} onChange={(value) => setReceivedOn(value || today)} />
      </Field>

      <Field label="Izoh" className="mt-3.5">
        <Input
          type="text"
          autoComplete="off"
          maxLength={200}
          value={comment}
          onChange={(e) => setComment(e.target.value)}
          placeholder="Masalan: naqd berildi"
        />
      </Field>

      {isOverdue && (
        <Field
          label="Va'da qilingan sana (ixtiyoriy)"
          className="mt-3.5"
          // An iPhone's date picker cannot empty the field by itself
          action={
            promised && (
              <Button size="s" look="ghost" onClick={() => setPromised("")} className="-my-2 -mr-3">
                Tozalash
              </Button>
            )
          }
          error={isPromisePast && "Sana bugundan oldin bo'lmasin."}
          hint={
            savesDateOnly && isCommentNew
              ? "Hozir faqat sana saqlanadi. Izoh to'lov yoki surish bilan birga yoziladi."
              : !promised && "Ijarachi qachon to'lashini aytgan bo'lsa, tanlang."
          }
        >
          <DateInput value={promised} onChange={setPromised} />
        </Field>
      )}

      <div className="mt-2.5">
        {alreadyPostponed ? (
          <Button wide disabled icon={CalendarClock}>
            Bu oy allaqachon 1 marta surilgan
          </Button>
        ) : (
          <>
            <Button
              look="ghost"
              wide
              icon={CalendarClock}
              aria-expanded={asksToPostpone}
              onClick={() => setAsksToPostpone((asks) => !asks)}
            >
              To&apos;lovni 1 oy keyinga surish
            </Button>
            <Fold open={asksToPostpone}>
              <div className="mt-1 rounded-control bg-warn-soft px-3.5 py-3 text-sm leading-snug text-warn-ink">
                Shu oy va undan keyingi to&apos;lanmagan oylar 1 oyga suriladi. Har bir oyni faqat bir marta surish
                mumkin.
                {postponeNote && <p className="mt-1.5 font-semibold break-words">Izoh: {postponeNote}</p>}
                <div className="mt-2.5 flex gap-2">
                  <Button
                    look="second"
                    state={stateOf("postpone")}
                    doneLabel="Surildi"
                    onClick={handlePostpone}
                    className="flex-1"
                  >
                    Ha, surilsin
                  </Button>
                  <Button onClick={() => setAsksToPostpone(false)}>Yo&apos;q</Button>
                </div>
              </div>
            </Fold>
          </>
        )}
      </div>
    </Sheet>
  );
}
