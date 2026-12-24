"use client";

import React, { useEffect, useState } from "react";
import { UserPlus, Users } from "lucide-react";
import { Driver, TenantRequest } from "@/types/fleet";
import { NothingFound } from "@/components/NothingFound";
import { RenterSheet } from "@/components/RenterSheet";
import { TenantRequests } from "@/components/TenantRequests";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, TapCard } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { LoadError } from "@/components/ui/LoadError";
import { Notice } from "@/components/ui/Notice";
import { Presence } from "@/components/ui/Presence";
import { SearchInput } from "@/components/ui/SearchInput";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { StaleNotice } from "@/components/ui/StaleNotice";
import { Tabs } from "@/components/ui/Tabs";
import { matches } from "@/lib/search";
import { showPhone } from "@/lib/utils";

type RenterFilter = "all" | "linked" | "unlinked";

/** From this many rows on a search field earns its place. */
export const SEARCH_FROM = 5;

export interface RentersProps {
  /** Null until the first load. */
  drivers: Driver[] | null;
  driversError: unknown;
  requests: TenantRequest[] | null;
  requestsError: unknown;
  inviteLink?: string | null;
  onInvite: () => void;
  /** Loads the renters and the requests again. A stable callback. */
  onReload: () => void;
  /** Reloads the renters and everything else, after a change. */
  onChanged: () => Promise<unknown>;
}

const activeOf = (driver: Driver) => driver.contracts.filter((c) => c.is_active);

/** With a running contract first, then the connected ones, then the rest; by name within each. */
const rank = (driver: Driver) => (activeOf(driver).length > 0 ? 0 : driver.is_approved ? 1 : 2);
const byImportance = (a: Driver, b: Driver) => rank(a) - rank(b) || a.full_name.localeCompare(b.full_name);

function RenterRow({ driver, onOpen }: { driver: Driver; onOpen: () => void }) {
  const active = activeOf(driver);

  return (
    <TapCard onClick={onOpen} className="p-4">
      <span className="flex items-start justify-between gap-2">
        <span className="min-w-0 text-base font-semibold break-words capitalize">{driver.full_name}</span>
        {driver.is_approved ? <Badge tone="paid">Ulangan</Badge> : <Badge>Ulanmagan</Badge>}
      </span>
      <span className="num mt-0.5 block text-sm text-mute">{showPhone(driver.phone)}</span>
      <span className="mt-3 flex items-baseline gap-2 border-t border-line pt-3 text-sm">
        {active.length > 0 ? (
          <>
            <span className="min-w-0 truncate font-semibold">{active[0].car_name}</span>
            <span className="num shrink-0 text-mute">{active[0].plate_number}</span>
            {active.length > 1 && <span className="ml-auto shrink-0 text-mute">yana {active.length - 1} ta</span>}
          </>
        ) : (
          <span className="text-mute">Faol shartnoma yo&apos;q</span>
        )}
      </span>
    </TapCard>
  );
}

/** The "Ijarachilar" part of the contracts page. */
export function RentersList({
  drivers,
  driversError,
  requests,
  requestsError,
  inviteLink,
  onInvite,
  onReload,
  onChanged,
  onOpenCar,
}: RentersProps & { onOpenCar: (carId: number) => void }) {
  const [filter, setFilter] = useState<RenterFilter>("all");
  const [query, setQuery] = useState("");
  const [openId, setOpenId] = useState<number | null>(null);

  // Renters connect in the bot: one who has just opened the link appears by itself
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") onReload();
    }, 10_000);
    return () => window.clearInterval(timer);
  }, [onReload]);

  const found = (drivers ?? []).filter((d) =>
    matches(query, [
      d.full_name,
      d.phone,
      d.secondary_phone,
      ...d.contracts.flatMap((c) => [c.car_name, c.plate_number]),
    ])
  );
  const linked = found.filter((d) => d.is_approved);
  const unlinked = found.filter((d) => !d.is_approved);
  const rows = [...(filter === "all" ? found : filter === "linked" ? linked : unlinked)].sort(byImportance);
  // Read from the list by id, so the open window follows every refresh
  const openRenter = drivers?.find((d) => d.id === openId) ?? null;
  const count = (list: Driver[]) => (drivers ? list.length : undefined);

  let list: React.ReactNode;
  if (drivers === null) {
    list =
      driversError !== null ? (
        <LoadError error={driversError} onRetry={onReload} />
      ) : (
        <Loading>
          {[1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-[112px]" />
          ))}
        </Loading>
      );
  } else if (drivers.length === 0) {
    list = (
      <Card>
        <EmptyState
          icon={Users}
          title="Hali ijarachi yo'q"
          text="Taklif havolasini yuboring: ijarachi uni ochishi bilan shu yerda chiqadi."
          action={
            inviteLink && (
              <Button look="main" icon={UserPlus} onClick={onInvite}>
                Ijarachi taklif qilish
              </Button>
            )
          }
        />
      </Card>
    );
  } else if (rows.length === 0) {
    list = query.trim() ? (
      <NothingFound query={query} onClear={() => setQuery("")} />
    ) : (
      <Card>
        <EmptyState icon={Users} title={filter === "linked" ? "Ulangan ijarachi yo'q" : "Ulanmagan ijarachi yo'q"} />
      </Card>
    );
  } else {
    list = (
      <div className="space-y-3">
        {rows.map((driver) => (
          <RenterRow key={driver.id} driver={driver} onOpen={() => setOpenId(driver.id)} />
        ))}
      </div>
    );
  }

  return (
    <>
      {requestsError !== null && requests === null && (
        <Notice
          tone="warn"
          className="mb-3"
          action={
            <Button size="s" look="card" onClick={onReload}>
              Qayta urinish
            </Button>
          }
        >
          Ulanish so&apos;rovlarini yuklab bo&apos;lmadi.
        </Notice>
      )}
      <TenantRequests requests={requests ?? []} onChanged={onReload} />

      {drivers !== null && (driversError !== null || (requests !== null && requestsError !== null)) && (
        <div className="mb-3">
          <StaleNotice error={driversError ?? requestsError} onRetry={onReload} />
        </div>
      )}

      <Tabs<RenterFilter>
        label="Ijarachilar ro'yxati"
        value={filter}
        onChange={setFilter}
        items={[
          { id: "all", label: "Barchasi", count: count(found) },
          { id: "linked", label: "Ulangan", count: count(linked) },
          { id: "unlinked", label: "Ulanmagan", count: count(unlinked) },
        ]}
      />
      {((drivers?.length ?? 0) >= SEARCH_FROM || query) && (
        <SearchInput value={query} onChange={setQuery} placeholder="Ism, telefon yoki mashina" className="mt-3" />
      )}
      <div key={filter} className="mt-3 animate-rise">
        {list}
      </div>

      <Presence>
        {openRenter && (
          <RenterSheet
            key={openRenter.id}
            renter={openRenter}
            inviteLink={inviteLink}
            onOpenCar={onOpenCar}
            onChanged={onChanged}
            onClose={() => setOpenId(null)}
          />
        )}
      </Presence>
    </>
  );
}
