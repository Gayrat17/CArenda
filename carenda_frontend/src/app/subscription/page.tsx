"use client";

import React, { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import { Check, Clock } from "lucide-react";
import {
  getSubscriptionSettings,
  getMySubscriptionStatus,
  getBootstrap,
} from "@/lib/api";
import { SubscriptionSettings, SubscriptionStatusResponse } from "@/types/subscription";
import { User } from "@/types/fleet";
import { Badge } from "@/components/ui/Badge";
import { Button, buttonClass } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Fact, Facts } from "@/components/ui/Facts";
import { LoadError } from "@/components/ui/LoadError";
import { Notice } from "@/components/ui/Notice";
import { Page } from "@/components/ui/Page";
import { PageHeader } from "@/components/ui/PageHeader";
import { Presence } from "@/components/ui/Presence";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { StaleNotice } from "@/components/ui/StaleNotice";
import { SubscriptionPaymentModal } from "@/components/SubscriptionPaymentModal";
import { notify } from "@/lib/notify";
import { useBackButton } from "@/lib/useBackButton";
import { useClientNow } from "@/lib/useIsClient";
import { formatDate, formatSum, getLocalDateString } from "@/lib/utils";

/** What a plan gives, line by line. */
function Features({ children }: { children: React.ReactNode[] }) {
  return (
    <ul className="mt-3 space-y-2 border-t border-line pt-3 text-[15px] leading-snug">
      {children.map((feature, index) => (
        <li key={index} className="flex gap-2.5">
          <Check className="mt-0.5 size-[18px] shrink-0 text-paid" aria-hidden="true" />
          <span className="min-w-0">{feature}</span>
        </li>
      ))}
    </ul>
  );
}

export default function SubscriptionPage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [subStatus, setSubStatus] = useState<SubscriptionStatusResponse | null>(null);
  const [subscriptionSettings, setSubscriptionSettings] = useState<SubscriptionSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [paymentModalOpen, setPaymentModalOpen] = useState(false);
  // null during SSR: Next.js forbids reading the clock while prerendering
  const nowMs = useClientNow();

  // Promise chain (not async/await) so every setState runs in a callback. `loading` covers
  // the first load only: a later refresh keeps the data on screen.
  const fetchData = useCallback(
    () =>
      Promise.allSettled([
        getBootstrap(),
        getMySubscriptionStatus({ forceRefresh: true }),
        getSubscriptionSettings({ forceRefresh: true }),
      ])
        .then(([boot, status, settings]) => {
          if (boot.status === "rejected") throw boot.reason;
          const me = boot.value?.me;
          if (!me) throw new Error("Server foydalanuvchi ma'lumotlarini qaytarmadi.");
          // The skeleton stays until the redirect happens.
          if (!me.is_onboarded) {
            router.replace("/login");
            return;
          }
          if (me.role === "ijarachi" || me.role === "user") {
            router.replace("/client");
            return;
          }
          // Checked after the role: these two may refuse a client, who is only redirected.
          if (status.status === "rejected") throw status.reason;
          if (settings.status === "rejected") throw settings.reason;
          const price = settings.value?.standart_price ?? settings.value?.standard_plan_price;
          if (!status.value?.plan || price == null) {
            throw new Error("Server obuna ma'lumotlarini qaytarmadi.");
          }
          setUser(me);
          setSubStatus(status.value);
          setSubscriptionSettings(settings.value);
          setLoadError(null);
          setLoading(false);
        })
        .catch((err: unknown) => {
          setLoadError(err);
          setLoading(false);
        })
        .finally(() => {
          setRefreshing(false);
        }),
    [router]
  );

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const goHome = () => router.push("/");
  useBackButton(goHome);

  const isFreePlan = subStatus?.plan !== "standard";
  const standartPrice =
    subscriptionSettings?.standart_price ?? subscriptionSettings?.standard_plan_price;

  const isFrozen = Boolean(subStatus?.is_frozen ?? user?.is_frozen);
  const isActive = Boolean(subStatus?.is_active) && !isFrozen;

  const remainingDays = subStatus?.remaining_days ?? 0;
  const expiresAt = subStatus?.expires_at ? new Date(subStatus.expires_at) : null;
  // By the date itself: a frozen account is not active although its time is not over
  const isOver = expiresAt !== null && nowMs !== null && expiresAt.getTime() < nowMs;

  const contractsCount =
    subStatus?.active_contracts_count ??
    subStatus?.contracts_count ??
    subStatus?.cars_count;

  const maxContracts = subscriptionSettings?.free_max_contracts;
  const freeDays = subscriptionSettings?.free_duration_days;
  const supportTelegram = subscriptionSettings?.support_telegram?.replace("@", "");
  const pendingReq = subStatus?.pending_request;

  const refreshData = () => {
    setRefreshing(true);
    fetchData();
  };

  const handlePaid = (message: string, detail: string) => {
    setPaymentModalOpen(false);
    notify(message, "success", detail);
    window.scrollTo(0, 0); // the new state is shown above the plans, the button is below them
    refreshData();
  };

  return (
    <Page>
      <PageHeader title="Tarif" onBack={goHome} />

      {loading ? (
        <Loading>
          <Skeleton className="h-44" />
          <Skeleton className="h-64" />
          <Skeleton className="h-56" />
        </Loading>
      ) : !subStatus || !subscriptionSettings || standartPrice === undefined ? (
        <LoadError error={loadError} onRetry={refreshData} busy={refreshing} />
      ) : (
        <div className="enter space-y-3">
          {loadError !== null && <StaleNotice error={loadError} onRetry={refreshData} busy={refreshing} />}

          {isFrozen && (
            <Notice
              tone="debt"
              reveal={false}
              title="Hisobingiz muzlatilgan"
              action={
                supportTelegram && (
                  <a
                    href={`https://t.me/${supportTelegram}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className={buttonClass({ look: "card", size: "s" })}
                  >
                    Administratorga yozish
                  </a>
                )
              }
            >
              Hisobingizni administrator muzlatgan. Qayta ochish uchun administrator bilan bog&apos;laning.
            </Notice>
          )}

          {!isFrozen && !isActive && (
            <Notice tone="warn" title="Obuna muddati tugagan">
              Yangi shartnoma tuzish uchun Standart tarifga o&apos;ting.
            </Notice>
          )}

          {pendingReq && (
            <Notice tone="brand" title="So'rovingiz ko'rib chiqilmoqda">
              {pendingReq.plan_display || "Standart"} tarif,{" "}
              <span className="num">{formatSum(pendingReq.amount)} so&apos;m</span>. Administrator tasdiqlagach, obuna
              yoqiladi.
            </Notice>
          )}

          <Card className="p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-sm text-mute">Joriy tarif</p>
                <p className="mt-0.5 text-[25px] leading-tight font-bold tracking-[-.02em]">
                  {isFreePlan ? "Free" : "Standart"}
                </p>
              </div>
              <Badge tone={isActive ? "paid" : "debt"}>
                {isFrozen ? "Muzlatilgan" : isActive ? "Faol" : "Muddati tugagan"}
              </Badge>
            </div>
            <Facts className="mt-3 border-t border-line pt-3">
              {isActive && (
                <Fact label="Qolgan muddat">{remainingDays > 0 ? `${remainingDays} kun` : "1 kundan kam"}</Fact>
              )}
              {expiresAt && (
                <Fact label={isOver ? "Tugagan sana" : "Amal qiladi"}>
                  {/* The server sends UTC: near midnight its date is not the local one */}
                  {formatDate(getLocalDateString(expiresAt))}
                  {!isOver && " gacha"}
                </Fact>
              )}
              <Fact label="Faol shartnomalar">
                {isFreePlan ? `${contractsCount} / ${maxContracts} ta` : `${contractsCount} ta, cheksiz`}
              </Fact>
            </Facts>
          </Card>

          <h2 className="px-0.5 pt-3 text-lg leading-tight font-bold">Tariflar</h2>

          <Card className="p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <h3 className="text-[19px] leading-tight font-bold">Standart</h3>
                <p className="mt-0.5 text-sm text-mute">Mashina va shartnomalar soni cheklanmagan</p>
              </div>
              {!isFreePlan && <Badge tone="brand">Sizning tarifingiz</Badge>}
            </div>
            <p className="mt-3 flex flex-wrap items-baseline gap-x-2">
              <span className="num text-[25px] leading-tight font-bold tracking-[-.02em]">
                {formatSum(standartPrice)} so&apos;m
              </span>
              <span className="text-sm text-mute">30 kunga</span>
            </p>
            <Features>
              <b className="font-semibold">Cheksiz mashina va shartnomalar</b>
              <>Free tarifidagi barcha imkoniyatlar</>
              <>Tezkor yordam, 24/7</>
            </Features>
            <Button look="main" size="l" wide className="mt-4" onClick={() => setPaymentModalOpen(true)}>
              {isFreePlan ? "Standart tarifga o'tish" : "30 kunga uzaytirish"}
            </Button>
          </Card>

          <Card className="p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <h3 className="text-[19px] leading-tight font-bold">Free</h3>
                <p className="mt-0.5 text-sm text-mute">Yangi foydalanuvchilar uchun</p>
              </div>
              {isFreePlan && <Badge tone="brand">Sizning tarifingiz</Badge>}
            </div>
            <p className="mt-3 flex flex-wrap items-baseline gap-x-2">
              <span className="text-[25px] leading-tight font-bold tracking-[-.02em]">Bepul</span>
              <span className="text-sm text-mute">{freeDays} kun davomida</span>
            </p>
            <Features>
              <>{maxContracts} tagacha shartnoma (mashina)</>
              <>Oylik to&apos;lovlar jadvali va hisob-kitob</>
              <>Excel hisobotlar</>
              <>Botdan avtomatik to&apos;lov eslatmalari</>
            </Features>
            <p className="mt-3 flex gap-2.5 text-sm leading-snug text-mute">
              <Clock className="mt-px size-[18px] shrink-0" aria-hidden="true" />
              {freeDays} kundan keyin Standart tarifga o&apos;tish kerak bo&apos;ladi.
            </p>
          </Card>

          {supportTelegram && (
            <Card className="flex items-center justify-between gap-3 p-4">
              <div className="min-w-0">
                <p className="font-semibold">Savolingiz bormi?</p>
                <p className="text-sm text-mute">Administratorga Telegramda yozing</p>
              </div>
              <a
                href={`https://t.me/${supportTelegram}`}
                target="_blank"
                rel="noopener noreferrer"
                className={buttonClass({ look: "second" })}
              >
                Yozish
              </a>
            </Card>
          )}
        </div>
      )}

      <Presence>
        {paymentModalOpen && standartPrice !== undefined && (
          <SubscriptionPaymentModal
            planType="standard"
            planName="Standart"
            planPrice={standartPrice}
            paymentSettings={subscriptionSettings}
            onClose={() => setPaymentModalOpen(false)}
            onSuccess={(asked) =>
              handlePaid(
                "So'rov yuborildi",
                asked ? "Administrator siz bilan bog'lanadi" : "To'lov tekshirilgach, obuna 30 kunga yoqiladi"
              )
            }
            onOnlinePaid={() => handlePaid("To'lov qabul qilindi", "Obuna 30 kunga yoqildi")}
          />
        )}
      </Presence>
    </Page>
  );
}
