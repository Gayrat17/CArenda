"use client";

import React, { useCallback, useEffect, useState } from "react";
import { BellRing, CheckCircle2, Phone } from "lucide-react";
import {
  ApiError,
  approveSuperadminRequest,
  getSuperadminArendators,
  getSuperadminIncome,
  getSuperadminRequests,
  rejectSuperadminRequest,
  triggerNotifications,
} from "@/lib/api";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { useRefreshOnReturn } from "@/lib/useRefreshOnReturn";
import { cleanPhoneNumber, formatDateTime, formatMonth, formatSum, showPhone } from "@/lib/utils";
import { SubscriptionIncome, SubscriptionRequest, SuperadminKpi } from "@/types/subscription";
import { Badge } from "@/components/ui/Badge";
import { Button, buttonClass } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Fact, Facts } from "@/components/ui/Facts";
import { Field, Textarea } from "@/components/ui/Field";
import { LoadError } from "@/components/ui/LoadError";
import { Meter } from "@/components/ui/Meter";
import { PageHeader } from "@/components/ui/PageHeader";
import { Presence } from "@/components/ui/Presence";
import { RefreshButton } from "@/components/ui/RefreshButton";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { StaleNotice } from "@/components/ui/StaleNotice";
import { Tabs } from "@/components/ui/Tabs";

type OpenWindow = { type: "approve" | "reject"; request: SubscriptionRequest } | { type: "remind" };

const requesterName = (request: SubscriptionRequest) =>
  request.user_name || request.user_username || "Arendator";

const requestText = (request: SubscriptionRequest) =>
  `${requesterName(request)}: ${formatSum(request.amount)} so'm.`;

function RequestCard({ request, onApprove, onReject }: {
  request: SubscriptionRequest;
  onApprove: () => void;
  onReject: () => void;
}) {
  return (
    <Card className="p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-[17px] leading-tight font-bold break-words capitalize">{requesterName(request)}</h3>
          <p className="num mt-0.5 text-sm text-mute">
            {request.user_phone ? showPhone(request.user_phone) : "Telefon raqami yo'q"}
          </p>
        </div>
        {request.user_phone && (
          <a
            href={`tel:${cleanPhoneNumber(request.user_phone)}`}
            aria-label={`${requesterName(request)}: qo'ng'iroq qilish`}
            className={buttonClass({ look: "second", square: true })}
          >
            <Phone className="size-5" aria-hidden="true" />
          </a>
        )}
      </div>
      <p className="num mt-2 text-[25px] leading-tight font-bold tracking-[-.02em]">{formatSum(request.amount)} so&apos;m</p>
      <p className="num mt-0.5 text-sm text-mute">Standart, 30 kun · {formatDateTime(request.created_at)}</p>
      {request.note && (
        <p className="mt-2.5 rounded-control bg-soft px-3.5 py-2.5 text-sm leading-snug break-words">{request.note}</p>
      )}
      <div className="mt-3 grid grid-cols-2 gap-2">
        <Button onClick={onReject}>Rad etish</Button>
        <Button look="main" onClick={onApprove}>
          Tasdiqlash
        </Button>
      </div>
    </Card>
  );
}

/** Yes or no to a payment that an arendator has reported. */
function ReviewWindow({ type, request, onReviewed, onClose }: {
  type: "approve" | "reject";
  request: SubscriptionRequest;
  /** The list on the page is out of date now. */
  onReviewed: () => void;
  onClose: () => void;
}) {
  const [reason, setReason] = useState("");
  const { run, busy, error, setError } = useAction<"review">();
  const isApproval = type === "approve";

  const handleConfirm = () =>
    void run("review", {
      request: () =>
        isApproval ? approveSuperadminRequest(request.id) : rejectSuperadminRequest(request.id, reason.trim()),
      onDone: () => {
        notify(isApproval ? "To'lov tasdiqlandi" : "So'rov rad etildi", "success", requesterName(request));
        onReviewed();
        onClose();
      },
      fallback: "",
      onError: (err) => {
        setError(err instanceof Error && err.message ? err.message : "Bajarilmadi. Qayta urinib ko'ring.");
        // 400: e.g. another admin has already reviewed the request
        if (err instanceof ApiError && err.status === 400) onReviewed();
      },
    });

  return (
    <ConfirmSheet
      title={isApproval ? "To'lovni tasdiqlaysizmi?" : "So'rovni rad etasizmi?"}
      text={
        isApproval
          ? `${requestText(request)} Standart tarif 30 kunga yoqiladi va arendatorga xabar boradi.`
          : `${requestText(request)} Arendatorga bot orqali xabar boradi.`
      }
      confirmLabel={isApproval ? "Tasdiqlash" : "Rad etish"}
      look={isApproval ? "main" : "danger"}
      busy={busy}
      error={error}
      onConfirm={handleConfirm}
      onClose={onClose}
    >
      {!isApproval && (
        <Field label="Sabab (ixtiyoriy)" hint="Sabab arendatorga yuboriladigan xabarga qo'shiladi.">
          <Textarea
            rows={3}
            maxLength={200}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Masalan: to'lov kelib tushmagan"
          />
        </Field>
      )}
    </ConfirmSheet>
  );
}

/** The daily reminders, sent now. */
function RemindersWindow({ onClose }: { onClose: () => void }) {
  const { run, busy, error } = useAction<"remind">();
  return (
    <ConfirmSheet
      title="Eslatmalar yuborilsinmi?"
      text="Bugungi eslatmalar soatini kutmasdan, hozir yuboriladi. Har bir arendatorning o'z sozlamasi hisobga olinadi. Bugun xabar olganlarga qayta yuborilmaydi."
      confirmLabel="Yuborish"
      busy={busy}
      error={error}
      onConfirm={() =>
        void run("remind", {
          request: triggerNotifications,
          onDone: ({ arendator_alerts_sent: arendators, ijarachi_alerts_sent: renters }) => {
            if (arendators + renters > 0)
              notify("Eslatmalar yuborildi", "success", `Arendatorlarga ${arendators} ta, ijarachilarga ${renters} ta`);
            else notify("Yangi xabar yuborilmadi", "info", "Bugungi eslatmalar ketgan yoki yuboriladigan to'lov yo'q.");
            onClose();
          },
          fallback: "Eslatmalarni yuborib bo'lmadi. Qayta urinib ko'ring.",
        })
      }
      onClose={onClose}
    />
  );
}

/** Requests that have been decided. Mounted while its tab is open. */
function ReviewedList({ reloadOn }: { reloadOn: unknown }) {
  const [reviewed, setReviewed] = useState<SubscriptionRequest[] | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [retrying, setRetrying] = useState(false);
  const [shown, setShown] = useState(5);

  const load = useCallback(
    () =>
      void getSuperadminRequests("reviewed")
        .then((rows) => {
          setReviewed(rows);
          setLoadError(null);
        })
        .catch(setLoadError)
        .finally(() => setRetrying(false)),
    []
  );

  // Again whenever the page reloads its own data
  useEffect(load, [load, reloadOn]);

  const retry = () => {
    setRetrying(true);
    load();
  };

  if (!reviewed) {
    return loadError !== null ? (
      <LoadError error={loadError} onRetry={retry} busy={retrying} />
    ) : (
      <Loading>
        <Skeleton className="h-24" />
        <Skeleton className="h-24" />
      </Loading>
    );
  }

  return (
    <div className="space-y-3">
      {loadError !== null && <StaleNotice error={loadError} onRetry={retry} busy={retrying} />}
      {reviewed.length === 0 ? (
        <Card className="p-4">
          <p className="text-[15px] leading-snug">Hali ko&apos;rilgan so&apos;rov yo&apos;q</p>
        </Card>
      ) : (
        reviewed.slice(0, shown).map((request) => (
          <Card key={request.id} className="p-4">
            <div className="flex items-start justify-between gap-3">
              <h3 className="min-w-0 text-[15px] leading-snug font-bold break-words capitalize">
                {requesterName(request)}
              </h3>
              <Badge tone={request.status === "approved" ? "paid" : "debt"}>
                {request.status === "approved" ? "Tasdiqlangan" : "Rad etilgan"}
              </Badge>
            </div>
            <p className="num mt-1 text-sm text-mute">
              <b className="text-ink">{formatSum(request.amount)} so&apos;m</b> ·{" "}
              {formatDateTime(request.reviewed_at ?? request.created_at)}
            </p>
            {request.admin_note && (
              <p className="mt-2 rounded-control bg-soft px-3.5 py-2.5 text-sm leading-snug break-words">
                {request.admin_note}
              </p>
            )}
          </Card>
        ))
      )}
      {reviewed.length > shown && (
        <Button look="ghost" wide onClick={() => setShown(shown + 5)}>
          Yana ko&apos;rsatish
        </Button>
      )}
    </div>
  );
}

function IncomeSection({ income }: { income: SubscriptionIncome }) {
  const current = income.months[0];
  const recent = income.months.slice(0, 6);
  const biggest = Math.max(...recent.map((month) => month.amount));

  return (
    <section>
      <h2 className="mb-2.5 px-0.5 text-[17px] font-bold">Obunalardan tushum</h2>
      <Card className="p-4">
        {income.count === 0 ? (
          <p className="text-[15px] leading-snug text-mute">Hali tushum yo&apos;q</p>
        ) : (
          <>
            <p className="text-sm text-mute">Shu oy</p>
            <p className="num text-[34px] leading-[1.15] font-bold tracking-[-.02em]">
              {formatSum(current.amount)} so&apos;m
            </p>
            <p className="num mb-3 text-sm text-mute">{current.count} ta to&apos;lov</p>
            <ul className="space-y-2.5 border-t border-line pt-3">
              {recent.map((month) => (
                <li key={month.month} className="grid grid-cols-[6.75rem_1fr_auto] items-center gap-2 text-sm">
                  <span className="num text-mute">{formatMonth(month.month)}</span>
                  <Meter part={biggest > 0 ? month.amount / biggest : 0} />
                  <span className="num min-w-[5.5rem] text-right font-semibold">{formatSum(month.amount)}</span>
                </li>
              ))}
            </ul>
            <p className="num mt-3 border-t border-line pt-3 text-[15px] font-semibold">
              Jami: {formatSum(income.total)} so&apos;m ({income.count} ta)
            </p>
          </>
        )}
      </Card>
    </section>
  );
}

export default function SuperadminHomePage() {
  // null until the first successful load: zeros would look like real figures.
  const [kpi, setKpi] = useState<SuperadminKpi | null>(null);
  const [requests, setRequests] = useState<SubscriptionRequest[]>([]);
  const [income, setIncome] = useState<SubscriptionIncome | null>(null);
  const [requestsTab, setRequestsTab] = useState<"pending" | "reviewed">("pending");
  const [loadError, setLoadError] = useState<unknown>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [openWindow, setOpenWindow] = useState<OpenWindow | null>(null);

  // Promise chain (not async/await) so every setState runs in a callback.
  const load = useCallback(
    () =>
      void Promise.all([
        getSuperadminArendators({ forceRefresh: true }),
        getSuperadminRequests("pending"),
        getSuperadminIncome(),
      ])
        .then(([lessors, pending, received]) => {
          if (!lessors?.kpi || !pending || !received?.months) throw new Error("Server bo'sh javob qaytardi.");
          setIncome(received);
          setKpi(lessors.kpi);
          setRequests(pending);
          setLoadError(null);
        })
        .catch(setLoadError)
        .finally(() => setRefreshing(false)),
    []
  );

  useEffect(load, [load]);
  // A request may have come while the app was in the background
  useRefreshOnReturn(load);

  const refresh = () => {
    setRefreshing(true);
    load();
  };

  return (
    <>
      <PageHeader
        title="Asosiy"
        subtitle="Superadmin paneli"
        action={<RefreshButton busy={refreshing} onClick={refresh} />}
      />

      {!kpi || !income ? (
        loadError !== null ? (
          <LoadError error={loadError} onRetry={refresh} busy={refreshing} />
        ) : (
          <Loading>
            <Skeleton className="h-48" />
            <Skeleton className="h-64" />
            <Skeleton className="h-40" />
          </Loading>
        )
      ) : (
        <div className="space-y-5">
          {loadError !== null && <StaleNotice error={loadError} onRetry={refresh} busy={refreshing} />}

          <section>
            <h2 className="mb-2.5 px-0.5 text-[17px] font-bold">To&apos;lov so&apos;rovlari</h2>
            <Tabs
              label="So'rovlar"
              value={requestsTab}
              onChange={setRequestsTab}
              items={[
                { id: "pending", label: "Kutilmoqda", count: requests.length },
                { id: "reviewed", label: "Ko'rilgan" },
              ]}
              className="mb-3"
            />
            {requestsTab === "reviewed" ? (
              <ReviewedList reloadOn={requests} />
            ) : requests.length === 0 ? (
              <Card className="flex items-center gap-3 p-4">
                <CheckCircle2 className="size-6 shrink-0 text-paid" aria-hidden="true" />
                <p className="text-[15px] leading-snug">Barcha so&apos;rovlar ko&apos;rib chiqilgan</p>
              </Card>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2">
                {requests.map((request) => (
                  <RequestCard
                    key={request.id}
                    request={request}
                    onApprove={() => setOpenWindow({ type: "approve", request })}
                    onReject={() => setOpenWindow({ type: "reject", request })}
                  />
                ))}
              </div>
            )}
          </section>

          <IncomeSection income={income} />

          <section>
            <h2 className="mb-2.5 px-0.5 text-[17px] font-bold">Umumiy holat</h2>
            <div className="grid gap-3 sm:grid-cols-2">
              <Card className="p-4">
                <p className="text-sm text-mute">Arendatorlar</p>
                <p className="num mb-3 text-[34px] leading-[1.15] font-bold tracking-[-.02em]">{kpi.total}</p>
                <Facts className="border-t border-line pt-3">
                  <Fact label="Standart">{kpi.standard}</Fact>
                  <Fact label="Free">{kpi.free}</Fact>
                  <Fact label="Muddati tugagan">{kpi.expired}</Fact>
                  <Fact label="Muzlatilgan">{kpi.frozen}</Fact>
                </Facts>
              </Card>
              <Card className="p-4">
                <p className="text-sm text-mute">Faol shartnomalar</p>
                <p className="num mb-3 text-[34px] leading-[1.15] font-bold tracking-[-.02em]">
                  {kpi.active_contracts ?? 0}
                </p>
                <Facts className="border-t border-line pt-3">
                  <Fact label="Jami shartnomalar">{kpi.total_contracts ?? 0}</Fact>
                  <Fact label="Mashinalar">{kpi.total_cars ?? 0}</Fact>
                  <Fact label="Ijarachilar">{kpi.total_drivers ?? 0}</Fact>
                </Facts>
              </Card>
            </div>
          </section>

          <Card className="p-4">
            <h2 className="font-semibold">To&apos;lov eslatmalari</h2>
            <p className="mt-0.5 text-sm leading-snug text-mute">
              Har bir arendator tanlagan vaqtda o&apos;zi yuboriladi. Kerak bo&apos;lsa, hozir ham yuborishingiz mumkin.
            </p>
            <Button icon={BellRing} wide onClick={() => setOpenWindow({ type: "remind" })} className="mt-3">
              Eslatmalarni yuborish
            </Button>
          </Card>
        </div>
      )}

      <Presence>
        {openWindow &&
          (openWindow.type === "remind" ? (
            <RemindersWindow onClose={() => setOpenWindow(null)} />
          ) : (
            <ReviewWindow {...openWindow} onReviewed={load} onClose={() => setOpenWindow(null)} />
          ))}
      </Presence>
    </>
  );
}
