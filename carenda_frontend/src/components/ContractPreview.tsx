"use client";

import React from "react";
import { CalculateResponse, ContractTermsPayload, Driver } from "@/types/fleet";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Fact, Facts } from "@/components/ui/Facts";
import { Notice } from "@/components/ui/Notice";
import { formatDate, formatPercent, formatUSD, showPhone } from "@/lib/utils";

interface ContractPreviewProps {
  carName: string;
  plateNumber: string;
  renter: Driver;
  terms: ContractTermsPayload;
  /** Counted by the server, exactly as they will be in the contract. */
  totals: CalculateResponse;
  busy: boolean;
  error: string | null;
  onConfirm: () => void;
  onClose: () => void;
}

/** The whole contract at a glance, before it is made. */
export function ContractPreview({
  carName,
  plateNumber,
  renter,
  terms,
  totals,
  busy,
  error,
  onConfirm,
  onClose,
}: ContractPreviewProps) {
  return (
    <ConfirmSheet
      title="Hammasi to'g'rimi?"
      confirmLabel="Ha, tuzish"
      cancelLabel="Orqaga"
      busy={busy}
      error={error}
      onConfirm={onConfirm}
      onClose={onClose}
    >
      <div className="rounded-control bg-soft p-3.5">
        <Facts>
          <Fact label="Mashina">
            <span className="block break-words whitespace-normal">{carName}</span>
            <span className="block text-sm font-normal text-mute">{plateNumber}</span>
          </Fact>
          <Fact label="Ijarachi">
            <span className="block break-words whitespace-normal capitalize">{renter.full_name}</span>
            <span className="block text-sm font-normal text-mute">{showPhone(renter.phone)}</span>
          </Fact>
        </Facts>
      </div>

      <div className="rounded-control bg-soft p-3.5">
        <Facts>
          <Fact label="Mashina narxi">{formatUSD(terms.car_price)}</Fact>
          <Fact label="Boshlang'ich to'lov">{formatUSD(terms.initial_payment)}</Fact>
          <Fact label="Yillik ustama">{formatPercent(terms.annual_percent)}%</Fact>
          <Fact label="Muddati">{terms.months_count} oy</Fact>
          <Fact label="Jami to'lanadi">{formatUSD(totals.total_amount)}</Fact>
          <Fact label="Har oylik to'lov" strong>
            {formatUSD(totals.monthly_amount)}
          </Fact>
          <Fact label="Birinchi to'lov">{formatDate(totals.first_due_date)}</Fact>
          <Fact label="Oxirgi to'lov">
            {formatDate(totals.last_due_date)}
            {totals.last_amount !== totals.monthly_amount && (
              <span className="block text-sm font-normal text-mute">{formatUSD(totals.last_amount)}</span>
            )}
          </Fact>
        </Facts>
      </div>

      {totals.overdue_count > 0 && (
        <Notice tone="warn">
          Boshlanish sanasi {formatDate(terms.start_date)}: {totals.overdue_count} oylik to&apos;lovning muddati
          allaqachon o&apos;tgan. Ular shartnoma tuzilishi bilan qarz bo&apos;lib ko&apos;rinadi.
        </Notice>
      )}
    </ConfirmSheet>
  );
}
