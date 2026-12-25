"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Car, CheckCircle2, Clock, FileSpreadsheet, Lock, Phone, RefreshCw, User as UserIcon } from "lucide-react";
import { ApiError, getClientDashboard, downloadClientContractExcel, getMe, logout } from "@/lib/api";
import { cx } from "@/lib/cx";
import { homePath } from "@/lib/identity";
import { notifyError } from "@/lib/notify";
import { useRefreshOnReturn } from "@/lib/useRefreshOnReturn";
import { bringIntoView, cleanPhoneNumber, formatDate, formatUSD, showPhone, sumMoney } from "@/lib/utils";
import { ClientContract, ClientDashboardResponse, ClientPaymentScheduleItem } from "@/types/fleet";
import { ClientProfile } from "@/components/ClientProfile";
import { MyClosedBadge } from "@/components/ClosedBadge";
import { OnlinePayButtons } from "@/components/OnlinePayButtons";
import { DueBadge } from "@/components/DueBadge";
import { daysUntil, isOpen, PaymentSchedule } from "@/components/PaymentSchedule";
import { Badge } from "@/components/ui/Badge";
import { Button, buttonClass, IconButton } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { EmptyState } from "@/components/ui/EmptyState";
import { LoadError } from "@/components/ui/LoadError";
import { Meter } from "@/components/ui/Meter";
import { Notice } from "@/components/ui/Notice";
import { Page } from "@/components/ui/Page";
import { PageHeader } from "@/components/ui/PageHeader";
import { RefreshButton } from "@/components/ui/RefreshButton";
import { Presence } from "@/components/ui/Presence";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { StaleNotice } from "@/components/ui/StaleNotice";
import { Tabs } from "@/components/ui/Tabs";

/** A contract with nothing to pay: closed, or paid to the end. */
function NothingToPay({ contract }: { contract: ClientContract }) {
  const transferredOn = contract.transferred_on;
  const isGood = contract.is_active || Boolean(transferredOn);
  const Icon = isGood ? CheckCircle2 : Lock;
  return (
    <Card className="flex items-center gap-3 p-4">
      <span
        className={cx(
          "grid size-12 shrink-0 place-items-center rounded-control",
          isGood ? "bg-paid-soft text-paid" : "bg-soft text-mute"
        )}
      >
        <Icon className="size-6" aria-hidden="true" />
      </span>
      <div className="min-w-0">
        <h2 className="text-base leading-tight font-semibold">
          {transferredOn
            ? "Mashina sizga o'tgan"
            : contract.is_active
              ? "Barcha oylar to'langan"
              : "Shartnoma yopilgan"}
        </h2>
        <p className="mt-0.5 text-sm leading-snug text-mute">
          {transferredOn
            ? `Arendator buni ${formatDate(transferredOn)} kuni belgilagan. `
            : !contract.is_active && contract.closed_at && `${formatDate(contract.closed_at)} kuni yopilgan. `}
          Bu shartnoma bo&apos;yicha qarz yo&apos;q.
        </p>
      </div>
    </Card>
  );
}

/** What has to be paid next, and by when. */
function NextPayment({ contract, onPaid }: { contract: ClientContract; onPaid: () => void }) {
  const next = contract.payments.find(isOpen);
  if (!contract.is_active || !next) return <NothingToPay contract={contract} />;

  const days = daysUntil(next.due_date);
  const overdue = contract.payments.filter((p) => isOpen(p) && p.days_overdue > 0);
  const paidPart = Number(next.paid_amount) || 0;

  return (
    <Card className="p-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-base font-semibold">Navbatdagi to&apos;lov</h2>
        <DueBadge days={days} />
      </div>
      <p
        className={cx(
          "num mt-1.5 text-[40px] leading-[1.1] font-bold tracking-[-.03em]",
          days < 0 && "text-debt"
        )}
      >
        {formatUSD(next.remaining_amount)}
      </p>
      <p className="mt-1 text-sm text-mute">
        {next.month_number}&#8209;oy to&apos;lovi, muddati <span className="num">{formatDate(next.due_date)}</span>
      </p>

      {paidPart > 0 && (
        <div className="mt-3">
          <Meter part={paidPart / (Number(next.expected_amount) || 1)} />
          <p className="mt-1.5 text-sm text-mute">
            <span className="num">{formatUSD(next.expected_amount)}</span> dan{" "}
            <span className="num text-paid">{formatUSD(next.paid_amount)}</span> to&apos;langan
          </p>
        </div>
      )}

      {days < 0 ? (
        <Notice tone="debt" reveal={false} className="mt-3.5">
          {overdue.length > 1 && (
            <p className="mb-0.5 font-semibold">
              Muddati o&apos;tgan jami:{" "}
              <span className="num">{formatUSD(sumMoney(overdue.map((p) => p.remaining_amount)))}</span>{" "}
              <span className="num">({overdue.length} oy)</span>
            </p>
          )}
          To&apos;lash uchun arendator bilan bog&apos;laning.
        </Notice>
      ) : (
        days === 0 && (
          <Notice tone="warn" className="mt-3.5">
            Bugun to&apos;lovning oxirgi kuni.
          </Notice>
        )
      )}

      <OnlinePayButtons
        key={next.id}
        purpose="rent"
        installmentId={next.id}
        quoteKey={next.remaining_amount}
        className="mt-4 border-t border-line pt-4"
        onPaid={onPaid}
      />
    </Card>
  );
}

function CarCard({ contract }: { contract: ClientContract }) {
  const paid = Number(contract.paid_total_usd) || 0;
  const total = Number(contract.total_amount) || 0;
  const paidMonths = contract.payments.filter((p) => p.status === "paid").length;

  return (
    <Card className="p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-base leading-tight font-semibold">{contract.car_name}</h2>
          <p className="mt-0.5 text-sm text-mute">
            <span className="num">{contract.plate_number}</span>
            {contract.car_year && ` · ${contract.car_year}`}
          </p>
        </div>
        <MyClosedBadge contract={contract} />
      </div>
      <div className="my-3 grid grid-cols-2 gap-3 border-t border-line pt-3">
        <p className="min-w-0">
          <b className="num block text-[22px] leading-[1.15] font-bold tracking-[-.02em] text-paid">
            {formatUSD(contract.paid_total_usd)}
          </b>
          <span className="text-[13px] text-mute">To&apos;langan</span>
        </p>
        <p className="min-w-0">
          <b className="num block text-[22px] leading-[1.15] font-bold tracking-[-.02em]">
            {formatUSD(contract.remaining_total_usd)}
          </b>
          <span className="text-[13px] text-mute">Qoldiq</span>
        </p>
      </div>
      <Meter part={paid / (total || 1)} />
      <p className="mt-2.5 flex flex-wrap justify-between gap-x-3 text-sm text-mute">
        <span>
          {contract.months_count} oydan {paidMonths} oyi to&apos;langan
        </span>
        <span>
          Jami <span className="num">{formatUSD(contract.total_amount)}</span>
        </span>
      </p>
    </Card>
  );
}

function OwnerCard({ contract }: { contract: ClientContract }) {
  return (
    <Card className="flex items-center justify-between gap-3 p-4">
      <div className="min-w-0">
        <p className="text-sm text-mute">Arendator</p>
        <p className="line-clamp-2 leading-tight font-semibold capitalize">{contract.owner_name}</p>
      </div>
      {contract.owner_phone && (
        <a
          href={`tel:${cleanPhoneNumber(contract.owner_phone)}`}
          className={cx(buttonClass({ look: "second" }), "shrink-0")}
        >
          <Phone className="size-5" aria-hidden="true" />
          Qo&apos;ng&apos;iroq
        </a>
      )}
    </Card>
  );
}

function History({ payments }: { payments: ClientPaymentScheduleItem[] }) {
  if (payments.length === 0) {
    return (
      <EmptyState
        icon={Clock}
        title="Hali to'lov yo'q"
        text="Arendator to'lovni kiritgach, shu yerda ko'rinadi."
        className="py-6"
      />
    );
  }
  return (
    <ul>
      {payments.map((p) => {
        const isPaid = p.status === "paid";
        return (
          <li key={p.id} className="border-t border-line py-3 first:border-t-0 first:pt-0 last:pb-0">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="flex flex-wrap items-center gap-x-2 gap-y-1 leading-tight font-semibold">
                  {p.month_number}&#8209;oy {!isPaid && <Badge tone="warn">Qisman</Badge>}
                </p>
                <p className="num mt-0.5 text-sm text-mute">{formatDate(p.paid_at || p.due_date)}</p>
              </div>
              <div className="shrink-0 text-right">
                <p className="num leading-tight font-semibold text-paid">+{formatUSD(p.paid_amount)}</p>
                {isOpen(p) && (
                  <p className="num mt-0.5 text-sm text-mute">Qoldiq {formatUSD(p.remaining_amount)}</p>
                )}
              </div>
            </div>
            {p.comment && <p className="mt-1 text-sm leading-snug break-words text-mute">{p.comment}</p>}
          </li>
        );
      })}
    </ul>
  );
}

/** Nobody has made a contract yet: what to do, or that only the arendator's step is left. */
function NoContract({ client, connectedTo, refreshing, onRefresh, onLogout }: {
  client: ClientDashboardResponse["client"];
  connectedTo: string;
  refreshing: boolean;
  onRefresh: () => void;
  onLogout: () => void;
}) {
  return (
    <div className="space-y-3">
      <Card>
        <EmptyState
          icon={Car}
          title={connectedTo ? "Shartnoma kutilmoqda" : "Shartnomangiz hali ulanmagan"}
          text={
            connectedTo ? (
              <>
                Siz <b className="font-semibold text-ink">{connectedTo}</b> bilan bog&apos;langansiz. Arendator shartnoma
                tuzishi bilan u shu yerda o&apos;zi chiqadi.
              </>
            ) : (
              <>
                <b className="font-semibold text-ink capitalize">{client.full_name}</b>, arendatoringizga bog&apos;lansangiz,
                shartnoma va to&apos;lovlaringiz shu yerda ko&apos;rinadi.
              </>
            )
          }
          action={
            <Button look="main" icon={RefreshCw} state={refreshing ? "busy" : undefined} onClick={onRefresh}>
              Yangilash
            </Button>
          }
        />
      </Card>

      {!connectedTo && (
        <>
          <Card className="p-4">
            <h2 className="font-semibold">Qanday bog&apos;lanaman?</h2>
            <ol className="mt-2.5 space-y-2.5 text-[15px] leading-snug">
              {[
                "Arendatoringizdan taklif havolasini yoki QR kodni so'rang.",
                "Havolani oching va Telegram botda «Start» tugmasini bosing.",
                "Bot so'rasa, telefon raqamingizni yuboring. Shu bilan bog'lanasiz.",
              ].map((step, index) => (
                <li key={step} className="flex gap-3">
                  <span className="grid size-6 shrink-0 place-items-center rounded-full bg-brand-soft text-[13px] font-semibold text-brand-ink">
                    {index + 1}
                  </span>
                  <span className="min-w-0 pt-0.5">{step}</span>
                </li>
              ))}
            </ol>
          </Card>
          <Notice tone="brand" title="Shartnomangiz allaqachon tuzilganmi?" className="rounded-card! p-4">
            Botga «📱 Telefon raqamni yuborish» tugmasi orqali raqamingizni yuboring. U arendator shartnomaga yozgan
            raqam bilan bir xil bo&apos;lishi kerak.
          </Notice>
        </>
      )}

      <Button look="ghost" wide onClick={onLogout}>
        Hisobdan chiqish yoki rolni almashtirish
      </Button>
    </div>
  );
}

export default function ClientPortalPage() {
  const router = useRouter();

  const [data, setData] = useState<ClientDashboardResponse | null>(null);
  const [selectedContractId, setSelectedContractId] = useState<number | null>(null);
  const [activeTab, setActiveTab] = useState<"schedule" | "history">("schedule");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [downloadingExcel, setDownloadingExcel] = useState(false);
  const [openWindow, setOpenWindow] = useState<"profile" | "logout" | null>(null);
  const [loggingOut, setLoggingOut] = useState(false);

  // Fetch client dashboard. Promise chain (not async/await) so every setState runs in a
  // callback; the initial load relies on loading=true from useState and refreshes go
  // through refreshDashboard(). selectedContractId is set via an updater, so picking a
  // contract no longer recreates this function and refetches the whole dashboard.
  // `quiet`: nobody asked for this refresh, so a failed one leaves the page as it is.
  const loadDashboard = useCallback(
    (forceRefresh = false, quiet = false) => {
      if (typeof window !== "undefined" && window.sessionStorage.getItem("carenda_logged_out") === "true") {
        router.replace("/login?logged_out=1");
        return Promise.resolve();
      }
      return getClientDashboard({ forceRefresh })
        .then((res) => {
          if (!res?.client?.is_onboarded) {
            router.replace("/login");
            return;
          }
          setError(null);
          setData(res);
          if (res.contracts.length > 0) {
            setSelectedContractId((current) => current ?? res.contracts[0].id);
          }
        })
        .catch(async (err: unknown) => {
          if (quiet) return;
          // 403: not a renter (e.g. an arendator) or not onboarded. "/" routes every
          // role to its own home and sends non-onboarded users to /login.
          if (err instanceof ApiError && (err.status === 403 || err.status === 401)) {
            const me = await getMe({ forceRefresh: true }).catch(() => null);
            if (!me?.is_onboarded || homePath(me) !== "/client") router.replace("/");
            // "/" would send this one right back, and the two pages would never stop: the
            // server's words are shown instead (a plain Error, as the login has not expired)
            else setError(new Error(err.message));
            return;
          }
          setError(err);
        })
        .finally(() => {
          setLoading(false);
          setRefreshing(false);
        });
    },
    [router]
  );

  const refreshDashboard = () => {
    setRefreshing(true);
    loadDashboard(true);
  };

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  // The arendator may make the contract while this page is already open: look for it when
  // the renter comes back, and every 10 seconds until there is one. While there is none,
  // a refused login must not stay hidden: the contract would never appear.
  const hasContract = Boolean(data?.contracts?.length);
  const refreshInBackground = useCallback(
    () => void loadDashboard(true, hasContract),
    [loadDashboard, hasContract]
  );
  useRefreshOnReturn(refreshInBackground, { intervalMs: hasContract ? undefined : 10_000 });

  const contracts = data?.contracts;
  const contract = useMemo(() => {
    if (!contracts?.length) return null;
    return contracts.find((c) => c.id === selectedContractId) || contracts[0];
  }, [contracts, selectedContractId]);

  // Months that received money, fully or partly
  const paymentHistory = useMemo(
    () => contract?.payments.filter((p) => parseFloat(p.paid_amount || "0") > 0 || p.status === "paid") ?? [],
    [contract]
  );

  const handleDownloadExcel = async () => {
    if (!contract) return;
    try {
      setDownloadingExcel(true);
      await downloadClientContractExcel(
        contract.id,
        `shartnoma_${contract.plate_number.replace(/\s+/g, "")}.xlsx`
      );
    } catch (err: unknown) {
      notifyError(err, "Excel hisobotini yuklab olishda xatolik yuz berdi.");
    } finally {
      setDownloadingExcel(false);
    }
  };

  if (loading || (!data && error === null)) {
    return (
      <Page className="space-y-3">
        <Loading className="mb-4 space-y-2 pt-1">
          <Skeleton className="h-7 w-48" small />
          <Skeleton className="h-4 w-32" small />
        </Loading>
        <Skeleton className="h-52" />
        <Skeleton className="h-20" />
        <Skeleton className="h-44" />
        <Skeleton className="h-64" />
      </Page>
    );
  }

  if (!data) return <LoadError fullScreen error={error} onRetry={refreshDashboard} busy={refreshing} />;

  const { client } = data;

  return (
    <Page>
      <PageHeader
        title={<span className="capitalize">{client.full_name}</span>}
        subtitle={client.phone && <span className="num">{showPhone(client.phone)}</span>}
        action={
          <div className="flex shrink-0 gap-2">
            <RefreshButton busy={refreshing} onClick={refreshDashboard} />
            <IconButton
              icon={UserIcon}
              label="Profil menyusi"
              look="card"
              onClick={() => setOpenWindow("profile")}
              className="rounded-full"
            />
          </div>
        }
      />

      {error !== null && (
        <div className="mb-3">
          <StaleNotice error={error} onRetry={refreshDashboard} busy={refreshing} />
        </div>
      )}

      {!contract ? (
        <NoContract
          client={client}
          connectedTo={data.connected_arendators?.join(", ") ?? ""}
          refreshing={refreshing}
          onRefresh={refreshDashboard}
          onLogout={() => setOpenWindow("logout")}
        />
      ) : (
        <>
          {data.contracts.length > 1 && (
            <div role="group" aria-label="Mashina" className="no-scrollbar -mx-3.5 mb-3 flex gap-2 overflow-x-auto px-3.5 py-1">
              {data.contracts.map((c) => {
                const isChosen = c.id === contract.id;
                return (
                  <Button
                    key={c.id}
                    ref={isChosen ? bringIntoView : undefined}
                    look={isChosen ? "main" : "card"}
                    aria-pressed={isChosen}
                    onClick={() => setSelectedContractId(c.id)}
                    className="shrink-0 whitespace-nowrap"
                  >
                    <span>
                      {c.car_name} <span className="num font-normal opacity-75">{c.plate_number}</span>
                    </span>
                    <MyClosedBadge contract={c} />
                  </Button>
                );
              })}
            </div>
          )}

          <div key={contract.id} className="enter space-y-3">
            <NextPayment contract={contract} onPaid={refreshDashboard} />
            <OwnerCard contract={contract} />
            <CarCard contract={contract} />

            <section className="space-y-3 pt-2">
              <Tabs<"schedule" | "history">
                label="To'lovlar"
                value={activeTab}
                onChange={setActiveTab}
                items={[
                  { id: "schedule", label: "To'lovlar jadvali" },
                  { id: "history", label: "Tarix", count: paymentHistory.length },
                ]}
              />
              <Card key={activeTab} className="animate-rise p-4">
                {activeTab === "schedule" ? (
                  <PaymentSchedule payments={contract.payments} notes={false} />
                ) : (
                  <History payments={paymentHistory} />
                )}
              </Card>
            </section>

            <Button
              wide
              size="l"
              look="card"
              icon={FileSpreadsheet}
              state={downloadingExcel ? "busy" : undefined}
              onClick={handleDownloadExcel}
            >
              Excel yuklab olish
            </Button>
          </div>
        </>
      )}

      <Presence>
        {openWindow === "profile" && (
          <ClientProfile
            client={client}
            contracts={data.contracts}
            activeContract={contract}
            onSelectContract={setSelectedContractId}
            onLogout={() => setOpenWindow("logout")}
            onClose={() => setOpenWindow(null)}
          />
        )}
      </Presence>
      <Presence>
        {openWindow === "logout" && (
          <ConfirmSheet
            title="Hisobdan chiqasizmi?"
            text="Keyin shu Telegram hisobingiz bilan qayta kirishingiz yoki rolni almashtirishingiz mumkin."
            confirmLabel="Chiqish"
            look="danger"
            busy={loggingOut}
            onConfirm={() => {
              setLoggingOut(true);
              void logout();
            }}
            onClose={() => setOpenWindow(null)}
          />
        )}
      </Presence>
    </Page>
  );
}
