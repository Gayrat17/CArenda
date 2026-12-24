"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Search, Users } from "lucide-react";
import { getSuperadminArendators, grantArendatorSubscription, setArendatorFrozen } from "@/lib/api";
import { cx } from "@/lib/cx";
import { haptic } from "@/lib/haptic";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { bringIntoView, cleanPhoneNumber, formatDate, formatSum, showPhone } from "@/lib/utils";
import { SuperadminArendatorItem, SuperadminKpi } from "@/types/subscription";
import { Badge, BadgeTone } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { EmptyState } from "@/components/ui/EmptyState";
import { Input } from "@/components/ui/Field";
import { LoadError } from "@/components/ui/LoadError";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { Presence } from "@/components/ui/Presence";
import { RefreshButton } from "@/components/ui/RefreshButton";
import { Sheet } from "@/components/ui/Sheet";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { StaleNotice } from "@/components/ui/StaleNotice";

type LessorFilter = "all" | "standard" | "free" | "expired" | "frozen";
type OpenWindow = { type: "grant" | "freeze"; lessor: SuperadminArendatorItem };

const STATES: Record<Exclude<LessorFilter, "all">, [label: string, tone: BadgeTone]> = {
  standard: ["Standart", "paid"],
  free: ["Free", "brand"],
  expired: ["Muddati tugagan", "warn"],
  frozen: ["Muzlatilgan", "debt"],
};
const FILTERS: [LessorFilter, string][] = [
  ["all", "Barchasi"],
  ["standard", "Standart"],
  ["free", "Free"],
  ["expired", "Muddati tugagan"],
  ["frozen", "Muzlatilgan"],
];
const TERMS: [days: number, label: string][] = [
  [30, "30 kun"],
  [90, "90 kun"],
  [365, "1 yil"],
];

const lessorName = (lessor: SuperadminArendatorItem) => lessor.full_name || lessor.username || "Arendator";

function LessorCard({ lessor, onGrant, onFreeze }: {
  lessor: SuperadminArendatorItem;
  onGrant: () => void;
  onFreeze: () => void;
}) {
  const [state, tone] = STATES[lessor.status_category];
  const link = "inline-flex min-h-9 items-center text-sm font-semibold text-brand-ink break-all";
  return (
    <Card className="flex flex-col p-4">
      <div className="flex items-start justify-between gap-3">
        <h2 className="min-w-0 text-[17px] leading-tight font-bold break-words capitalize">{lessorName(lessor)}</h2>
        <Badge tone={tone}>{state}</Badge>
      </div>
      <p className="flex flex-wrap gap-x-4">
        {lessor.phone && (
          <a href={`tel:${cleanPhoneNumber(lessor.phone)}`} title="Qo'ng'iroq qilish" className={cx("num", link)}>
            {showPhone(lessor.phone)}
          </a>
        )}
        {lessor.username && (
          <a href={`https://t.me/${lessor.username}`} target="_blank" rel="noopener noreferrer" className={link}>
            @{lessor.username}
          </a>
        )}
      </p>
      <p className="num text-sm leading-snug text-mute">
        {lessor.cars_count} ta mashina, {lessor.active_contracts_count} ta faol shartnoma
      </p>
      <p className="num text-sm leading-snug text-mute">
        {!lessor.expires_date
          ? "Muddat belgilanmagan"
          : lessor.days_delta < 0
            ? `${formatDate(lessor.expires_date)} kuni tugagan`
            : `${formatDate(lessor.expires_date)} gacha, ${lessor.days_delta} kun qoldi`}
      </p>
      {lessor.pending_request && (
        <p className="mt-2.5">
          <Badge tone="warn">To&apos;lov so&apos;rovi bor</Badge>
        </p>
      )}
      <div className="mt-auto grid grid-cols-2 gap-2 pt-3">
        <Button look="second" onClick={onGrant} className="px-2!">
          Tarif berish
        </Button>
        <Button onClick={onFreeze} className="px-2!">
          {lessor.is_frozen ? "Qayta ochish" : "Muzlatish"}
        </Button>
      </div>
    </Card>
  );
}

/** The Standart plan without a payment request. */
function GrantWindow({ lessor, onChanged, onClose }: {
  lessor: SuperadminArendatorItem;
  onChanged: () => void;
  onClose: () => void;
}) {
  const [days, setDays] = useState(30);
  const { run, stateOf, busy, error } = useAction<"grant">();
  const request = lessor.pending_request;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void run("grant", {
      request: () => grantArendatorSubscription(lessor.id, days),
      onDone: ({ arendator }) => {
        const until = arendator?.expires_date;
        notify("Standart tarif berildi", "success", until ? `${lessorName(lessor)}, ${formatDate(until)} gacha` : lessorName(lessor));
        onChanged();
        onClose();
      },
      fallback: "Tarifni berib bo'lmadi. Qayta urinib ko'ring.",
    });
  };

  return (
    <Sheet
      title="Standart tarif berish"
      subtitle={<span className="capitalize">{lessorName(lessor)}</span>}
      busy={busy}
      onSubmit={handleSubmit}
      onClose={onClose}
      footer={
        <Button type="submit" look="main" size="l" wide state={stateOf("grant")} doneLabel="Berildi">
          Tarif berish
        </Button>
      }
    >
      <div className="space-y-3">
        {request && (
          <Notice tone="warn" title={`To'lov so'rovi bor: ${formatSum(request.amount)} so'm, ${formatDate(request.created_at)}`}>
            Tarif berilsa, bu so&apos;rov ham tasdiqlangan deb yopiladi va kunlar ikkinchi marta qo&apos;shilmaydi.
          </Notice>
        )}
        {lessor.is_frozen && <Notice tone="warn">Hisob muzlatilgan. Tarif berilsa, u qayta ochiladi.</Notice>}
        <div>
          <p className="mb-1.5 text-sm leading-5 font-semibold">Necha kunga?</p>
          <div role="group" aria-label="Necha kunga?" className="grid grid-cols-3 gap-2">
            {TERMS.map(([term, label]) => (
              <Button
                key={term}
                look={days === term ? "second" : "soft"}
                aria-pressed={days === term}
                onClick={() => setDays(term)}
                className="num px-1!"
              >
                {label}
              </Button>
            ))}
          </div>
          <p className="mt-1.5 text-[13px] leading-snug text-mute">
            {lessor.expires_date && lessor.days_delta >= 0
              ? `Hozirgi muddat ${formatDate(lessor.expires_date)} da tugaydi, kunlar shunga qo'shiladi.`
              : "Kunlar bugundan hisoblanadi."}{" "}
            Arendatorga bot orqali xabar boradi.
          </p>
        </div>
        {error && <Notice tone="debt">{error}</Notice>}
      </div>
    </Sheet>
  );
}

function FreezeWindow({ lessor, onChanged, onClose }: {
  lessor: SuperadminArendatorItem;
  onChanged: () => void;
  onClose: () => void;
}) {
  const { run, busy, error } = useAction<"freeze">();
  const name = lessorName(lessor);
  const freeze = !lessor.is_frozen;
  return (
    <ConfirmSheet
      title={freeze ? "Hisob muzlatilsinmi?" : "Hisob qayta ochilsinmi?"}
      text={
        freeze
          ? `${name} yangi shartnoma tuza olmaydi va to'lovlarni kirita olmaydi, ijarachilariga eslatma bormaydi. Ma'lumotlar o'chmaydi, istalgan vaqtda qayta ochasiz.`
          : `${name} yana shartnoma tuza oladi va to'lovlarni kirita oladi.`
      }
      confirmLabel={freeze ? "Muzlatish" : "Qayta ochish"}
      look={freeze ? "danger" : "main"}
      busy={busy}
      error={error}
      onConfirm={() =>
        void run("freeze", {
          request: () => setArendatorFrozen(lessor.id, freeze),
          onDone: () => {
            notify(freeze ? "Hisob muzlatildi" : "Hisob qayta ochildi", "success", name);
            onChanged();
            onClose();
          },
          fallback: "Bajarilmadi. Qayta urinib ko'ring.",
        })
      }
      onClose={onClose}
    />
  );
}

export default function SuperadminLessorsPage() {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<LessorFilter>("all");
  const [kpi, setKpi] = useState<SuperadminKpi | null>(null);
  // The last list that came, and the search and filter it belongs to
  const [list, setList] = useState<{ key: string; lessors: SuperadminArendatorItem[] } | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [openWindow, setOpenWindow] = useState<OpenWindow | null>(null);
  const requestSeq = useRef(0);
  const listKey = `${filter}:${search}`;

  const load = useCallback(() => {
    // Only the newest request may change the screen: an older one can answer later.
    const seq = ++requestSeq.current;
    getSuperadminArendators({ search, filter, forceRefresh: true })
      .then((res) => {
        if (seq !== requestSeq.current) return;
        if (!res?.arendators || !res.kpi) throw new Error("Server bo'sh javob qaytardi.");
        setKpi(res.kpi);
        setList({ key: `${filter}:${search}`, lessors: res.arendators });
        setLoadError(null);
      })
      .catch((err: unknown) => {
        if (seq === requestSeq.current) setLoadError(err);
      })
      .finally(() => {
        if (seq !== requestSeq.current) return;
        setLoading(false);
        setRefreshing(false);
      });
  }, [search, filter]);

  // A short wait, so that not every letter of a search is a request
  useEffect(() => {
    const timer = setTimeout(() => {
      setLoading(true);
      load();
    }, 250);
    return () => clearTimeout(timer);
  }, [load]);

  const refresh = () => {
    setRefreshing(true);
    load();
  };

  // A list loaded for another search or filter must not be shown as this one's result
  const lessors = list?.key === listKey ? list.lessors : null;
  const counts: Record<LessorFilter, number | undefined> = {
    all: kpi?.total,
    standard: kpi?.standard,
    free: kpi?.free,
    expired: kpi?.expired,
    frozen: kpi?.frozen,
  };

  return (
    <>
      <PageHeader
        title="Arendatorlar"
        subtitle="Hisoblar va tariflar"
        action={<RefreshButton busy={refreshing} onClick={refresh} />}
      />

      <div className="relative">
        <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-3.5 size-5 -translate-y-1/2 text-mute" />
        <Input
          type="search"
          enterKeyHint="search"
          aria-label="Arendatorni qidirish"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Ism, telefon yoki username"
          className="bg-card! pl-11 shadow-card"
        />
      </div>

      {/* As wide as the screen: the last one is cut off, which shows that there is more */}
      <div role="group" aria-label="Holati bo'yicha" className="no-scrollbar -mx-3.5 mb-1 flex gap-2 overflow-x-auto px-3.5 py-3">
        {FILTERS.map(([id, label]) => {
          const isOpen = filter === id;
          return (
            <Button
              key={id}
              ref={isOpen ? bringIntoView : undefined}
              size="s"
              look={isOpen ? "main" : "card"}
              aria-pressed={isOpen}
              onClick={() => {
                if (isOpen) return;
                haptic("select");
                setFilter(id);
              }}
              className="shrink-0 whitespace-nowrap"
            >
              {label}
              {counts[id] !== undefined && <span className={cx("num", isOpen ? "opacity-80" : "text-mute")}>{counts[id]}</span>}
            </Button>
          );
        })}
      </div>

      {loadError !== null && lessors && (
        <div className="mb-3">
          <StaleNotice error={loadError} onRetry={refresh} busy={refreshing} />
        </div>
      )}

      {lessors && lessors.length > 0 ? (
        <div className="grid gap-3 sm:grid-cols-2">
          {lessors.map((lessor) => (
            <LessorCard
              key={lessor.id}
              lessor={lessor}
              onGrant={() => setOpenWindow({ type: "grant", lessor })}
              onFreeze={() => setOpenWindow({ type: "freeze", lessor })}
            />
          ))}
        </div>
      ) : lessors ? (
        <Card>
          <EmptyState
            icon={Users}
            title="Arendator topilmadi"
            text="Qidiruv yoki tanlangan holat bo'yicha hech kim yo'q."
            action={
              (search || filter !== "all") && (
                <Button
                  look="second"
                  onClick={() => {
                    setSearch("");
                    setFilter("all");
                  }}
                >
                  Barchasini ko&apos;rsatish
                </Button>
              )
            }
          />
        </Card>
      ) : loadError !== null && !loading ? (
        <LoadError error={loadError} onRetry={refresh} busy={refreshing} />
      ) : (
        <Loading className="grid gap-3 sm:grid-cols-2">
          {[1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-44" />
          ))}
        </Loading>
      )}

      <Presence>
        {openWindow &&
          (openWindow.type === "grant" ? (
            <GrantWindow lessor={openWindow.lessor} onChanged={load} onClose={() => setOpenWindow(null)} />
          ) : (
            <FreezeWindow lessor={openWindow.lessor} onChanged={load} onClose={() => setOpenWindow(null)} />
          ))}
      </Presence>
    </>
  );
}
