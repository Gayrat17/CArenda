"use client";

import React, { useEffect, useState, useCallback, useMemo, useRef } from "react";
import { useRouter } from "next/navigation";
import { getBootstrap, getCachedBootstrapSync, getDrivers, getTenantRequests } from "@/lib/api";
import { homePath } from "@/lib/identity";
import { useRefreshOnReturn } from "@/lib/useRefreshOnReturn";
import {
  BootstrapResponse,
  CarListItem,
  DashboardResponse,
  Driver,
  OverduePaymentItem,
  TenantRequest,
  User,
} from "@/types/fleet";
import { BottomNav, NavTab } from "@/components/BottomNav";
import { DashboardTab, type Settled } from "@/components/DashboardTab";
import { CarsTab, type ContractFilter } from "@/components/CarsTab";
import { ContractTab } from "@/components/ContractTab";
import { SettingsTab } from "@/components/SettingsTab";
import { PaymentModal, type PaymentTarget } from "@/components/PaymentModal";
import { ReportTab } from "@/components/ReportTab";
import { LimitModal } from "@/components/LimitModal";
import { ReminderModal } from "@/components/ReminderModal";
import { InviteModal } from "@/components/InviteModal";
import { CarDetailModal } from "@/components/CarDetailModal";
import { CarendaSkeleton } from "@/components/CarendaSkeleton";
import { LoadError } from "@/components/ui/LoadError";
import { Presence } from "@/components/ui/Presence";

/** The order of the pages, for the direction they come in from. */
const PAGE_ORDER: NavTab[] = ["dashboard", "report", "cars", "contract", "settings"];

/** Why a new contract cannot be added now; null when it can. Mirrors the checks in ContractTab. */
function getContractLimit(
  user: User | null,
  dashboard: DashboardResponse | null,
  cars: CarListItem[]
): { title: string; reason: string; actionLabel?: string } | null {
  const limit = (title: string, fallback: string, actionLabel?: string) => ({
    title,
    reason: dashboard?.create_contract_error || fallback,
    actionLabel,
  });
  const maxContracts = user?.free_max_contracts ?? 3;

  if (user?.is_frozen) {
    return limit(
      "Hisob muzlatilgan",
      "Hisobingiz muzlatilgan. Iltimos, administrator bilan bog'laning yoki to'lovni amalga oshiring.",
      "Batafsil"
    );
  }
  if (user?.is_subscription_active === false) {
    return limit(
      "Obuna muddati tugagan",
      "Obuna muddatingiz tugagan. Yangi shartnoma tuzish uchun Standart tarifga o'ting."
    );
  }
  // An old cached dashboard has no can_create_contract: count the contracts here then.
  const canCreate =
    dashboard?.can_create_contract ??
    (user?.plan === "standard" ||
      cars.filter((c) => Boolean(c.active_contract_summary)).length < maxContracts);
  if (!canCreate) {
    return limit(
      "Limit tugadi",
      `Free tarif limiti tugadi (maksimum ${maxContracts} ta shartnoma). Davom etish uchun Standart tarifga o'ting.`
    );
  }
  // The car limit only blocks adding a new car: a free car already in the fleet can still be rented.
  if (user?.can_add_car === false && !cars.some((c) => c.status === "available")) {
    return limit(
      "Limit tugadi",
      `Tarif bo'yicha mashinalar limiti to'lgan (${user.cars_count ?? 0} / ${user.cars_limit ?? 0}). Davom etish uchun Standart tarifga o'ting.`
    );
  }
  return null;
}

export function CarendaApp() {
  const router = useRouter();
  // `back` is null until the first change of page: the app opens with another animation.
  const [{ page: activeTab, back }, setPage] = useState<{ page: NavTab; back: boolean | null }>({
    page: "dashboard",
    back: null,
  });
  const setActiveTab = (page: NavTab) =>
    setPage((prev) =>
      prev.page === page
        ? prev
        : { page, back: PAGE_ORDER.indexOf(page) < PAGE_ORDER.indexOf(prev.page) }
    );
  // Filter the contracts tab opens with; the dashboard KPI cards deep-link into it.
  const [contractsFilter, setContractsFilter] = useState<ContractFilter>("all");

  // Each tab opens at its top; otherwise the previous tab's scroll position carries over.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [activeTab, contractsFilter]);

  // Immediate synchronous cache hydration from memory / localStorage
  const [cachedBoot] = useState<BootstrapResponse | null>(() => getCachedBootstrapSync());

  // Extract verified user only if valid cache exists; never guess or assume role
  const getInitialUser = (): User | null => {
    if (cachedBoot?.me?.is_onboarded) return cachedBoot.me;
    return null;
  };

  const [user, setUser] = useState<User | null>(getInitialUser);
  const [dashboard, setDashboard] = useState<DashboardResponse | null>(
    () => (cachedBoot?.me?.is_onboarded && cachedBoot?.me?.role === "arendator" ? cachedBoot?.dashboard : null)
  );
  const [cars, setCars] = useState<CarListItem[]>(
    () => (cachedBoot?.me?.is_onboarded && cachedBoot?.me?.role === "arendator" ? cachedBoot?.cars || [] : [])
  );
  // null = not loaded yet
  const [drivers, setDrivers] = useState<Driver[] | null>(null);
  const [driversError, setDriversError] = useState<unknown>(null);
  const [requests, setRequests] = useState<TenantRequest[] | null>(null);
  const [requestsError, setRequestsError] = useState<unknown>(null);
  const lastDriversLoad = useRef(0);
  const lastRequestsLoad = useRef(0);
  const [loading, setLoading] = useState<boolean>(() => !cachedBoot?.me?.is_onboarded);
  // What the last load failed with; older data, when there is any, stays on the screen.
  const [loadError, setLoadError] = useState<unknown>(null);
  // Only the newest load counts: a slower, older answer must not put back stale numbers.
  const lastLoad = useRef(0);

  // Modals & Navigation Selection State
  const [selectedCarForDetailId, setSelectedCarForDetailId] = useState<number | null>(null);
  const [selectedCarForRent, setSelectedCarForRent] = useState<CarListItem | null>(null);
  const [activePaymentTarget, setActivePaymentTarget] = useState<PaymentTarget | null>(null);
  const [settled, setSettled] = useState<Settled | null>(null);

  const [limitNotice, setLimitNotice] = useState<ReturnType<typeof getContractLimit>>(null);
  const [reminderTarget, setReminderTarget] = useState<OverduePaymentItem | null>(null);
  const [inviteOpen, setInviteOpen] = useState(false);

  // A failed reload keeps the previous list; an answer that comes after a newer one is dropped.
  const loadDrivers = useCallback((forceRefresh: boolean): Promise<void> => {
    const load = ++lastDriversLoad.current;
    return getDrivers({ forceRefresh })
      .then((list) => {
        if (load !== lastDriversLoad.current) return;
        setDrivers(list);
        setDriversError(null);
      })
      .catch((err: unknown) => {
        if (load === lastDriversLoad.current) setDriversError(err);
      });
  }, []);

  /** Renters who wait for an answer. */
  const loadRequests = useCallback((): Promise<void> => {
    const load = ++lastRequestsLoad.current;
    return getTenantRequests()
      .then((list) => {
        if (load !== lastRequestsLoad.current) return;
        setRequests(list);
        setRequestsError(null);
      })
      .catch((err: unknown) => {
        if (load === lastRequestsLoad.current) setRequestsError(err);
      });
  }, []);

  // Single-request bootstrap call to eliminate multiple roundtrips. Written as a promise
  // chain (not async/await) so every setState runs in a callback, never synchronously
  // inside the mount effect.
  const loadData = useCallback((forceRefresh = false): Promise<void> => {
    if (typeof window !== "undefined" && window.sessionStorage.getItem("carenda_logged_out") === "true") {
      // Leaving the page; the skeleton stays up until the redirect lands.
      router.replace("/login?logged_out=1");
      return Promise.resolve();
    }

    const load = ++lastLoad.current;
    return getBootstrap({ forceRefresh })
      .then((boot) => {
        if (load !== lastLoad.current) return;
        setLoadError(null);
        if (!boot?.me) {
          router.replace("/login");
          return;
        }
        // Anyone but an arendator is sent away by the effect below.
        setUser(boot.me);
        if (!boot.me.is_onboarded || homePath(boot.me) !== "/") return;

        if (boot.dashboard) setDashboard(boot.dashboard);
        if (boot.cars) setCars(boot.cars);

        // Lazily fetch drivers for ContractTab in background without blocking
        loadDrivers(forceRefresh);
      })
      .catch((err: unknown) => {
        console.error("Failed to load platform data via bootstrap:", err);
        if (load === lastLoad.current) setLoadError(err);
      })
      .finally(() => {
        setLoading(false);
      });
  }, [router, loadDrivers]);

  useEffect(() => {
    // Scrolling the page must not minimize the app
    if (typeof window !== "undefined" && window.Telegram?.WebApp) {
      try {
        window.Telegram.WebApp.disableVerticalSwipes?.();
      } catch {
        // ignore if not supported in current client
      }
    }
    // Pinch-zoom ataylab bloklanmaydi: ko'rishi past foydalanuvchilar uchun kerak.
    // Input fokusida iOS avto-zoom globals.css dagi 16px qoidasi bilan oldi olingan,
    // double-tap zoom esa `touch-action: manipulation` bilan.
    loadData(true);
  }, [loadData]);

  // Renters connect in the bot, so keep the lists fresh: when their tab opens, when the
  // arendator comes back to the app, and every 10 seconds while they look at the form or at
  // the list of renters (which sees to that itself).
  const contractsPageOpen = activeTab === "cars";
  const rentersWanted = activeTab === "contract" || contractsPageOpen;
  const reloadDrivers = useCallback(() => void loadDrivers(true), [loadDrivers]);
  const reloadRenters = useCallback(() => {
    void loadDrivers(true);
    if (contractsPageOpen) void loadRequests();
  }, [contractsPageOpen, loadDrivers, loadRequests]);
  useEffect(() => {
    if (rentersWanted) reloadRenters();
  }, [rentersWanted, reloadRenters]);
  useRefreshOnReturn(contractsPageOpen ? reloadRenters : reloadDrivers, {
    enabled: rentersWanted,
    intervalMs: contractsPageOpen ? undefined : 10_000,
  });

  const [detailRefreshTrigger, setDetailRefreshTrigger] = useState(0);

  // Everything on the screen, the open contract window included.
  const refreshAll = useCallback(() => {
    void loadData(true);
    setDetailRefreshTrigger((prev) => prev + 1);
  }, [loadData]);

  /** After a change to a renter: the list first, then everything else. */
  const refreshRenters = () => Promise.all([loadData(true), loadDrivers(true), loadRequests()]).then(() => {
    setDetailRefreshTrigger((prev) => prev + 1);
  });

  // A renter may have paid online, or a day may have passed, while the app was in the background.
  useRefreshOnReturn(refreshAll);

  // Every way into the contract form goes through here, so a limit is told before the form.
  const openContractForm = (car?: CarListItem) => {
    const limit = getContractLimit(user, dashboard, cars);
    if (limit) {
      setLimitNotice(limit);
      return;
    }
    setContractsFilter("all");
    setSelectedCarForRent(car ?? null);
    setActiveTab("contract");
  };

  // Rent car action from CarDetailModal
  const handleRentCar = (carDetail: { id: number; default_price: string }) => {
    const matched = cars.find((c) => c.id === carDetail.id);
    if (matched) openContractForm(matched);
  };

  // Contract created successfully
  const handleContractCreated = (carId: number) => {
    loadData(true);
    setSelectedCarForRent(null);
    setSelectedCarForDetailId(carId);
    setActiveTab("cars");
  };

  const overdueCount = dashboard?.overdue_payments?.length || 0;
  const overdueContractIds = useMemo(
    () => new Set(dashboard?.overdue_payments?.map((p) => p.contract_id) || []),
    [dashboard?.overdue_payments]
  );

  // This page is the arendator's; everyone else has their own.
  const home = !user ? null : user.is_onboarded ? homePath(user) : "/login";
  useEffect(() => {
    if (home && home !== "/") router.replace(home);
  }, [home, router]);

  if (loadError !== null && !user) {
    return (
      <LoadError
        error={loadError}
        fullScreen
        onRetry={() => {
          setLoadError(null);
          setLoading(true);
          void loadData(true);
        }}
      />
    );
  }

  if (loading || !user || home !== "/") return <CarendaSkeleton />;

  return (
    <main className="relative mx-auto min-h-app w-full max-w-md overflow-x-hidden bg-page px-3.5 pt-4 pb-[calc(7rem+var(--safe-bottom))] text-ink">
      <div
        key={activeTab}
        style={{ "--from": back ? "-18px" : "18px" } as React.CSSProperties}
        className={back === null ? "enter" : "animate-page"}
      >
        {activeTab === "dashboard" && (
          <DashboardTab
            user={user}
            dashboard={dashboard}
            loadError={loadError}
            settled={settled}
            onRefresh={() => loadData(true)}
            onPaymentClick={setActivePaymentTarget}
            onRemind={setReminderTarget}
            onInvite={() => setInviteOpen(true)}
            onAddContract={() => openContractForm()}
            onOpenReport={() => setActiveTab("report")}
            onOpenContracts={(filter) => {
              setContractsFilter(filter);
              setActiveTab("cars");
            }}
          />
        )}

        {activeTab === "report" && (
          <ReportTab dashboard={dashboard} onBack={() => setActiveTab("dashboard")} />
        )}

        {activeTab === "cars" && (
          <CarsTab
            key={contractsFilter}
            initialFilter={contractsFilter}
            closedContractsCount={dashboard?.completed_contracts_count || 0}
            cars={cars}
            loading={loading}
            overdueContractIds={overdueContractIds}
            onNavigateTab={(tab) => (tab === "contract" ? openContractForm() : setActiveTab(tab))}
            onSelectCar={(id) => setSelectedCarForDetailId(id)}
            renters={{
              drivers,
              driversError,
              requests,
              requestsError,
              inviteLink: user.invite_link,
              onInvite: () => setInviteOpen(true),
              onReload: reloadRenters,
              onChanged: refreshRenters,
            }}
            onOpenRenters={reloadRenters}
          />
        )}

        {activeTab === "contract" && (
          <ContractTab
            user={user}
            cars={cars}
            drivers={drivers}
            driversFailed={driversError !== null}
            onReloadDrivers={() => {
              setDriversError(null);
              loadDrivers(true);
            }}
            selectedCarForRent={selectedCarForRent}
            onSuccess={handleContractCreated}
            onNavigateCars={() => setActiveTab("cars")}
          />
        )}

        {activeTab === "settings" && (
          <SettingsTab
            user={user}
            activeContractsCount={dashboard?.active_contracts_count || 0}
            onRefreshUser={(updatedUser) => {
              if (updatedUser) {
                setUser(updatedUser);
              }
              loadData(true);
            }}
          />
        )}
      </div>

      <BottomNav
        activeTab={activeTab}
        onTabChange={(tab) => {
          if (tab === "contract") {
            if (activeTab !== "contract") openContractForm();
            return;
          }
          setContractsFilter("all");
          setSelectedCarForRent(null);
          setActiveTab(tab);
        }}
        overdueCount={overdueCount}
      />

      {/* Windows. Several can be open at once, each in its own <Presence>. */}
      <Presence>
        {activePaymentTarget && (
          <PaymentModal
            key={activePaymentTarget.id}
            payment={activePaymentTarget}
            onClose={() => setActivePaymentTarget(null)}
            onSuccess={(change) => {
              const contractId = activePaymentTarget.contract_id;
              setSettled(change && contractId ? { contractId, change } : null);
              refreshAll();
            }}
          />
        )}
      </Presence>

      <Presence>
        {limitNotice && (
          <LimitModal
            title={limitNotice.title}
            reason={limitNotice.reason}
            actionLabel={limitNotice.actionLabel}
            closeLabel="Yopish"
            onClose={() => setLimitNotice(null)}
          />
        )}
      </Presence>

      <Presence>
        {reminderTarget && (
          <ReminderModal
            key={reminderTarget.contract_id}
            contractId={reminderTarget.contract_id}
            renterName={reminderTarget.driver_name}
            carName={reminderTarget.car_name}
            plate={reminderTarget.plate_number}
            phone={reminderTarget.driver_phone}
            onClose={() => setReminderTarget(null)}
            onDone={() => void loadData(true)}
            onInvite={() => {
              setReminderTarget(null);
              setInviteOpen(true);
            }}
          />
        )}
      </Presence>

      <Presence>
        {inviteOpen && user.invite_link && (
          <InviteModal inviteLink={user.invite_link} onClose={() => setInviteOpen(false)} />
        )}
      </Presence>

      <Presence>
        {selectedCarForDetailId && (
          <CarDetailModal
            key={selectedCarForDetailId}
            carId={selectedCarForDetailId}
            inviteLink={user.invite_link}
            refreshTrigger={detailRefreshTrigger}
            onClose={() => setSelectedCarForDetailId(null)}
            onRentClick={handleRentCar}
            onPaymentClick={setActivePaymentTarget}
            onRefreshParent={() => void loadData(true)}
          />
        )}
      </Presence>
    </main>
  );
}
