"use client";

import React, { useState } from "react";
import type { LucideIcon } from "lucide-react";
import { CalendarClock, Car, Check, CheckCircle2, ChevronRight, Copy, LogOut, Phone } from "lucide-react";
import { ClientContract, ClientDashboardResponse } from "@/types/fleet";
import { cx } from "@/lib/cx";
import { useCopy } from "@/lib/useCopy";
import { cleanPhoneNumber, formatUSD, showPhone, sumMoney } from "@/lib/utils";
import { MyClosedBadge } from "@/components/ClosedBadge";
import { isOpen } from "@/components/PaymentSchedule";
import { RentLine } from "@/components/RentLine";
import { Button, buttonClass } from "@/components/ui/Button";
import { Fact, Facts } from "@/components/ui/Facts";
import { Notice } from "@/components/ui/Notice";
import { Sheet } from "@/components/ui/Sheet";

interface ClientProfileProps {
  client: ClientDashboardResponse["client"];
  contracts: ClientContract[];
  activeContract: ClientContract | null;
  onSelectContract: (contractId: number) => void;
  onLogout: () => void;
  onClose: () => void;
}

type View = "menu" | "cars" | "prepay" | "payoff";

function MenuRow({ icon: Icon, title, text, danger, onClick }: {
  icon: LucideIcon;
  title: string;
  text: React.ReactNode;
  danger?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex w-full cursor-pointer touch-manipulation items-center gap-3 border-t border-line py-3 text-left first:border-t-0"
    >
      <span
        className={cx(
          "grid size-11 shrink-0 place-items-center rounded-control",
          danger ? "bg-debt-soft text-debt-ink" : "bg-soft text-mute"
        )}
      >
        <Icon className="size-5" aria-hidden="true" />
      </span>
      <span className="min-w-0 flex-1">
        <span className={cx("block leading-tight font-semibold", danger && "text-debt-ink")}>{title}</span>
        <span className="mt-0.5 block text-sm leading-snug text-mute">{text}</span>
      </span>
      <ChevronRight className="size-5 shrink-0 text-mute" aria-hidden="true" />
    </button>
  );
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const { copied, copy } = useCopy();
  return (
    <Button
      size="s"
      icon={Copy}
      aria-label={label}
      className="shrink-0"
      state={copied ? "done" : undefined}
      doneLabel="Nusxalandi"
      onClick={() => copy(text)}
    >
      Nusxalash
    </Button>
  );
}

function CallOwner({ phone }: { phone: string }) {
  return (
    <a href={`tel:${cleanPhoneNumber(phone)}`} className={buttonClass({ look: "main", size: "l", wide: true })}>
      <Phone className="size-5" aria-hidden="true" />
      Arendatorga qo&apos;ng&apos;iroq qilish
    </a>
  );
}

function CarsView({ contracts, activeContract, onSelect }: {
  contracts: ClientContract[];
  activeContract: ClientContract | null;
  onSelect: (contractId: number) => void;
}) {
  return (
    <div className="space-y-2">
      {contracts.map((contract) => {
        const isChosen = contract.id === activeContract?.id;
        return (
          <button
            key={contract.id}
            type="button"
            aria-pressed={isChosen}
            onClick={() => onSelect(contract.id)}
            className={cx(
              "on-soft block w-full cursor-pointer touch-manipulation rounded-control bg-soft p-3.5 text-left ring-2 ring-inset",
              isChosen ? "ring-brand" : "ring-transparent"
            )}
          >
            <span className="flex items-start justify-between gap-3">
              <span className="min-w-0">
                <span className="block leading-tight font-semibold">{contract.car_name}</span>
                <span className="mt-0.5 block text-sm text-mute">
                  <span className="num">{contract.plate_number}</span>
                  {contract.car_year && ` · ${contract.car_year}`}
                </span>
              </span>
              {isChosen ? (
                <span className="grid size-6 shrink-0 place-items-center rounded-full bg-brand text-white">
                  <Check className="size-4" strokeWidth={3} aria-hidden="true" />
                </span>
              ) : (
                <MyClosedBadge contract={contract} />
              )}
            </span>
            <span className="mt-2.5 grid grid-cols-2 gap-3 border-t border-line pt-2.5 text-sm">
              <span>
                <b className="num block font-semibold">{formatUSD(contract.monthly_amount)}</b>
                <span className="text-mute">Oylik to&apos;lov</span>
              </span>
              <span>
                <b className="num block font-semibold">{formatUSD(contract.remaining_total_usd)}</b>
                <span className="text-mute">Qoldiq</span>
              </span>
            </span>
            <span className="mt-2 block truncate text-sm text-mute">Arendator: {contract.owner_name}</span>
          </button>
        );
      })}
    </div>
  );
}

/** How to pay for some months at once. The payment itself is entered by the arendator. */
function PrepayView({ contract }: { contract: ClientContract }) {
  const openPayments = contract.payments.filter(isOpen);
  const options = [1, 2, 3, 6].filter((m) => m <= openPayments.length);
  const [picked, setPicked] = useState(1);
  // Fall back to the largest option when the picked one no longer fits this contract
  const months = options.includes(picked) ? picked : options[options.length - 1] ?? 0;

  return (
    <div className="space-y-4">
      {options.length === 0 ? (
        <Notice tone="paid">Barcha oylar to&apos;langan.</Notice>
      ) : (
        <div>
          <p className="mb-2 text-sm font-semibold">Necha oy uchun to&apos;laysiz?</p>
          <div className="grid grid-cols-4 gap-2">
            {options.map((m) => (
              <Button key={m} look={m === months ? "second" : "soft"} aria-pressed={m === months} onClick={() => setPicked(m)}>
                {m} oy
              </Button>
            ))}
          </div>
          <p className="num mt-4 text-[34px] leading-[1.1] font-bold tracking-[-.03em]">
            {formatUSD(sumMoney(openPayments.slice(0, months).map((p) => p.remaining_amount)))}
          </p>
          <p className="mt-1 text-sm text-mute">
            {months > 1 ? `Navbatdagi ${months} oy to'lanadi` : "Navbatdagi oy to'lanadi"}
          </p>
        </div>
      )}

      <div className="on-soft rounded-control bg-soft p-3.5 text-[15px] leading-relaxed">
        <p className="font-semibold">Qanday to&apos;lanadi</p>
        <p className="mt-1">
          Pulni arendatorga o&apos;tkazing. Paynet yoki karta uchun uning telefon raqami:
        </p>
        <div className="my-2.5 flex min-h-9 items-center justify-between gap-2">
          <b className="num text-[17px]">{contract.owner_phone ? showPhone(contract.owner_phone) : "Raqam kiritilmagan"}</b>
          {contract.owner_phone && (
            <CopyButton text={contract.owner_phone.replace(/\s+/g, "")} label="Arendator raqamini nusxalash" />
          )}
        </div>
        <p className="text-mute">
          Keyin chek rasmini arendatorga Telegramda yuboring. U to&apos;lovni kiritgach, shu ilovada ko&apos;rinadi.
        </p>
      </div>
    </div>
  );
}

/** What is left to pay to finish the contract now. */
function PayoffView({ contract }: { contract: ClientContract }) {
  const openMonths = contract.payments.filter(isOpen).length;
  const paidMonths = contract.payments.filter((p) => p.status === "paid").length;

  return (
    <div className="space-y-4">
      <div>
        <p className="text-sm text-mute">Qarzni bugun to&apos;liq yopish uchun</p>
        <p className="num mt-0.5 text-[34px] leading-[1.1] font-bold tracking-[-.03em]">
          {formatUSD(contract.remaining_total_usd)}
        </p>
        <p className="mt-1 text-sm text-mute">Qolgan {openMonths} oylik to&apos;lov</p>
      </div>
      <Facts className="rounded-control bg-soft p-3.5">
        <Fact label="Shartnoma summasi">{formatUSD(contract.total_amount)}</Fact>
        <Fact label={`To'langan (${paidMonths} oy)`} tone="paid">
          {formatUSD(contract.paid_total_usd)}
        </Fact>
        <Fact label="Qoldiq" strong>
          {formatUSD(contract.remaining_total_usd)}
        </Fact>
      </Facts>
      <Notice tone="brand" title="Mashinani rasmiylashtirish">
        Qarz to&apos;liq yopilgach, mashinani nomingizga o&apos;tkazish tartibi va muddatini arendator bilan kelishing.
      </Notice>
    </div>
  );
}

/** The renter's own page: who they are, and what they can do besides the monthly payment. */
export function ClientProfile({
  client,
  contracts,
  activeContract,
  onSelectContract,
  onLogout,
  onClose,
}: ClientProfileProps) {
  // null until something has been opened: only then does the menu itself slide in
  const [view, setView] = useState<View | null>(null);
  // Only a contract that is still running can be paid
  const running = activeContract?.is_active ? activeContract : null;
  const contractNumber = activeContract?.invite_code;
  const carLine = activeContract && <RentLine car={activeContract.car_name} plate={activeContract.plate_number} />;

  const pages: Record<View, { title: React.ReactNode; subtitle?: React.ReactNode; content: React.ReactNode; footer?: React.ReactNode }> = {
    menu: {
      title: <span className="capitalize">{client.full_name}</span>,
      subtitle: <span className="num">{client.phone ? showPhone(client.phone) : "Telefon raqami kiritilmagan"}</span>,
      content: (
        <>
          {contractNumber && (
            <div className="on-soft mb-2 rounded-control bg-soft p-3.5">
              <div className="flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-sm text-mute">Shartnoma raqami</p>
                  <p className="text-[17px] leading-tight font-bold break-all select-all">{contractNumber}</p>
                </div>
                <CopyButton text={contractNumber} label="Shartnoma raqamini nusxalash" />
              </div>
              <p className="mt-1.5 text-[13px] leading-snug text-mute">
                Arendator bilan gaplashganda shu raqamni ayting.
              </p>
            </div>
          )}
          {contracts.length > 1 && (
            <MenuRow
              icon={Car}
              title={`Mening mashinalarim (${contracts.length})`}
              text={<>Hozir: {carLine}</>}
              onClick={() => setView("cars")}
            />
          )}
          {running && (
            <>
              <MenuRow
                icon={CalendarClock}
                title="Oldindan to'lash"
                text="Bir necha oylik to'lov summasi va raqam"
                onClick={() => setView("prepay")}
              />
              <MenuRow
                icon={CheckCircle2}
                title="Qarzni to'liq yopish"
                text="Shartnomani muddatidan oldin tugatish"
                onClick={() => setView("payoff")}
              />
            </>
          )}
          <MenuRow
            icon={LogOut}
            danger
            title="Hisobdan chiqish"
            text="Keyin qayta kirish yoki rolni almashtirish mumkin"
            onClick={onLogout}
          />
        </>
      ),
    },
    cars: {
      title: "Mening mashinalarim",
      subtitle: `${contracts.length} ta shartnoma`,
      content: (
        <CarsView
          contracts={contracts}
          activeContract={activeContract}
          onSelect={(id) => {
            onSelectContract(id);
            onClose();
          }}
        />
      ),
    },
    prepay: {
      title: "Oldindan to'lash",
      subtitle: carLine,
      content: running && <PrepayView contract={running} />,
      footer: running?.owner_phone && <CallOwner phone={running.owner_phone} />,
    },
    payoff: {
      title: "Qarzni to'liq yopish",
      subtitle: carLine,
      content: running && <PayoffView contract={running} />,
      footer: running?.owner_phone && <CallOwner phone={running.owner_phone} />,
    },
  };
  const page = pages[view ?? "menu"];
  const isInside = view !== null && view !== "menu";

  return (
    <Sheet
      title={page.title}
      subtitle={page.subtitle}
      footer={page.footer}
      onBack={isInside ? () => setView("menu") : undefined}
      onClose={onClose}
    >
      <div
        key={view}
        className={view ? "animate-page" : undefined}
        style={view === "menu" ? ({ "--from": "-18px" } as React.CSSProperties) : undefined}
      >
        {page.content}
      </div>
    </Sheet>
  );
}
