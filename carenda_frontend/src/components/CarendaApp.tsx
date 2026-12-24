"use client";

import React, { useEffect, useState, useCallback, useMemo, useRef } from "react";
import { useRouter } from "next/navigation";
import { ApiError, getBootstrap, getCachedBootstrapSync, getDrivers } from "@/lib/api";
import { useRefreshOnReturn } from "@/lib/useRefreshOnReturn";
import {
  BootstrapResponse,
  CarListItem,
  DashboardResponse,
  Driver,
  OverduePaymentItem,
  UpcomingPaymentItem,
  Payment,
  User,
} from "@/types/fleet";
import { BottomNav, NavTab } from "@/components/BottomNav";
import { DashboardTab } from "@/components/DashboardTab";
import { CarsTab, type ContractFilter } from "@/components/CarsTab";
import { ContractTab } from "@/components/ContractTab";
import { SettingsTab } from "@/components/SettingsTab";
import { PaymentModal } from "@/components/PaymentModal";
import { ReportTab } from "@/components/ReportTab";
import { LimitModal } from "@/components/LimitModal";
import { ReminderModal } from "@/components/ReminderModal";
import { InviteModal } from "@/components/InviteModal";
import { CarDetailModal } from "@/components/CarDetailModal";
import { CarendaSkeleton } from "@/components/CarendaSkeleton";
import { Clock, RefreshCw, WifiOff } from "lucide-react";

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
      "Obunani faollashtirish"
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
  const [activeTab, setActiveTab] = useState<NavTab>("dashboard");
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
  const [driversFailed, setDriversFailed] = useState(false);
  const [loading, setLoading] = useState<boolean>(() => !cachedBoot?.me?.is_onboarded);
  // Bootstrap yuklanmadi va ko'rsatish uchun keshdagi ma'lumot ham yo'q
  const [loadFailed, setLoadFailed] = useState<"network" | "login" | null>(null);
  // The last reload failed while older data stays on the screen.
  const [refreshFailed, setRefreshFailed] = useState<"network" | "login" | null>(null);
  const userRef = useRef(user);
  useEffect(() => {
    userRef.current = user;
  }, [user]);

  // Modals & Navigation Selection State
  const [selectedCarForDetailId, setSelectedCarForDetailId] = useState<number | null>(null);
  const [selectedCarForRent, setSelectedCarForRent] = useState<CarListItem | null>(null);

  interface PaymentTargetModal {
    id: number;
    month_number?: number;
    due_date: string;
    expected_amount: string;
    paid_amount: string;
    remaining_amount: string;
    car_name?: string;
    driver_name?: string;
    comment?: string;
    is_postponed?: boolean;
    promised_date?: string | null;
  }
  const [activePaymentTarget, setActivePaymentTarget] = useState<PaymentTargetModal | null>(null);

  const [limitNotice, setLimitNotice] = useState<ReturnType<typeof getContractLimit>>(null);
  const [reminderTarget, setReminderTarget] = useState<OverduePaymentItem | null>(null);
  const [inviteOpen, setInviteOpen] = useState(false);

  // A failed reload keeps the previous list.
  const loadDrivers = useCallback((forceRefresh: boolean): Promise<void> => {
    return getDrivers({ forceRefresh })
      .then((list) => {
        setDrivers(list);
        setDriversFailed(false);
      })
      .catch(() => {
        setDriversFailed(true);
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

    return getBootstrap({ forceRefresh })
      .then((boot) => {
        setLoadFailed(null);
        setRefreshFailed(null);
        if (!boot?.me) {
          router.replace("/login");
          return;
        }
        setUser(boot.me);
        if (!boot.me.is_onboarded) {
          router.replace("/login");
          return;
        }
        if (boot.me.role === "superadmin" || boot.me.is_superuser || boot.me.is_superadmin) {
          router.replace("/superadmin");
          return;
        }
        if (boot.me.role === "ijarachi" || boot.me.role === "user") {
          router.replace("/client");
          return;
        }

        if (boot.dashboard) setDashboard(boot.dashboard);
        if (boot.cars) setCars(boot.cars);

        // Lazily fetch drivers for ContractTab in background without blocking
        loadDrivers(forceRefresh);
      })
      .catch((err) => {
        console.error("Failed to load platform data via bootstrap:", err);
        // Keshdagi foydalanuvchi bo'lsa, eski ma'lumot ko'rsatilaveradi; aks holda
        // skeleton abadiy aylanib qolmasligi uchun xato ekrani chiqadi.
        // Telegram's login data is valid for a limited time and only reopening the app
        // renews it: trying again would never help.
        const refused = err instanceof ApiError && (err.status === 401 || err.status === 403);
        if (userRef.current) {
          setRefreshFailed(refused ? "login" : "network");
          return;
        }
        setLoadFailed(refused ? "login" : "network");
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

  // Renters connect in the bot, so keep the list fresh: when the tab opens, when the
  // arendator comes back to the app, and every 10 seconds while they look at the form.
  const contractTabOpen = activeTab === "contract";
  const reloadDrivers = useCallback(() => void loadDrivers(true), [loadDrivers]);
  useEffect(() => {
    if (contractTabOpen) reloadDrivers();
  }, [contractTabOpen, reloadDrivers]);
  useRefreshOnReturn(reloadDrivers, { enabled: contractTabOpen, intervalMs: 10_000 });

  const [detailRefreshTrigger, setDetailRefreshTrigger] = useState(0);

  const handlePaymentSuccess = useCallback(async () => {
    await loadData(true);
    setDetailRefreshTrigger((prev) => prev + 1);
  }, [loadData]);

  // Handlers for payments
  const handleOpenOverduePayment = (item: OverduePaymentItem | UpcomingPaymentItem) => {
    setActivePaymentTarget({
      id: item.id,
      month_number: item.month_number,
      due_date: item.due_date,
      expected_amount: item.expected_amount,
      paid_amount: item.paid_amount,
      remaining_amount: item.remaining_amount,
      car_name: item.car_name,
      driver_name: item.driver_name,
      comment: item.comment,
      is_postponed: item.is_postponed,
      promised_date: "promised_date" in item ? item.promised_date : null,
    });
  };

  const handleOpenSchedulePayment = (
    payment: Payment,
    carName: string,
    driverName: string
  ) => {
    setActivePaymentTarget({
      id: payment.id,
      month_number: payment.month_number,
      due_date: payment.due_date,
      expected_amount: payment.expected_amount,
      paid_amount: payment.paid_amount,
      remaining_amount: payment.remaining_amount,
      car_name: carName,
      driver_name: driverName,
      comment: payment.comment,
      is_postponed: payment.is_postponed,
      promised_date: payment.promised_date,
    });
  };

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

  // Redirect in useEffect (never during render phase) to satisfy React Router rules
  useEffect(() => {
    if (!user) return;
    if (!user.is_onboarded) {
      router.replace("/login");
    } else if (user.role === "ijarachi" || user.role === "user") {
      router.replace("/client");
    }
  }, [user, router]);

  if (loadFailed && !user) {
    const mustReopen = loadFailed === "login";
    return (
      <main className="min-h-app flex flex-col items-center justify-center gap-4 px-6 text-center bg-slate-50 text-slate-900">
        <div className="w-14 h-14 rounded-2xl bg-rose-50 text-rose-600 flex items-center justify-center">
          {mustReopen ? (
            <Clock className="w-7 h-7" aria-hidden="true" />
          ) : (
            <WifiOff className="w-7 h-7" aria-hidden="true" />
          )}
        </div>
        <div className="space-y-1">
          <h1 className="text-base font-bold">
            {mustReopen ? "Ilovani qaytadan oching" : "Ma'lumotlarni yuklab bo'lmadi"}
          </h1>
          <p className="text-sm text-slate-500">
            {mustReopen
              ? "Kirish muddati tugagan. Ilovani yopib, botdagi tugma orqali qaytadan oching."
              : "Internet aloqasini tekshirib, qaytadan urinib ko'ring."}
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            if (mustReopen) {
              window.Telegram?.WebApp?.close?.();
              return;
            }
            setLoadFailed(null);
            setLoading(true);
            loadData(true);
          }}
          className="inline-flex items-center gap-2 py-3 px-5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-bold text-sm transition active:scale-95"
        >
          {mustReopen ? (
            "Ilovani yopish"
          ) : (
            <>
              <RefreshCw className="w-4 h-4" aria-hidden="true" />
              Qayta urinish
            </>
          )}
        </button>
      </main>
    );
  }

  // Block rendering Arendator UI unless strictly verified as onboarded Arendator
  if (
    loading ||
    !user ||
    !user.is_onboarded ||
    user.role === "ijarachi" ||
    user.role === "user"
  ) {
    return <CarendaSkeleton />;
  }

  return (
    <main className="w-full max-w-md mx-auto min-h-app bg-slate-50 text-slate-900 pb-[calc(6rem+var(--safe-bottom))] px-4 pt-4 relative overflow-x-hidden">
      {/* Active Tab View */}
      {activeTab === "dashboard" && (
        <DashboardTab
          user={user}
          dashboard={dashboard}
          refreshFailed={refreshFailed}
          onRefresh={() => loadData(true)}
          onPaymentClick={handleOpenOverduePayment}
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
        />
      )}

      {activeTab === "contract" && (
        <ContractTab
          user={user}
          cars={cars}
          drivers={drivers}
          driversFailed={driversFailed}
          onReloadDrivers={() => {
            setDriversFailed(false);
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

      {/* Sticky Bottom Navigation Bar */}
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

      {/* Modals */}
      {activePaymentTarget && (
        <PaymentModal
          key={activePaymentTarget.id}
          payment={activePaymentTarget}
          onClose={() => setActivePaymentTarget(null)}
          onSuccess={handlePaymentSuccess}
        />
      )}

      {limitNotice && (
        <LimitModal
          title={limitNotice.title}
          reason={limitNotice.reason}
          actionLabel={limitNotice.actionLabel}
          closeLabel="Yopish"
          onClose={() => setLimitNotice(null)}
        />
      )}

      {reminderTarget && (
        <ReminderModal
          key={reminderTarget.contract_id}
          contractId={reminderTarget.contract_id}
          renterName={reminderTarget.driver_name}
          phone={reminderTarget.driver_phone}
          onClose={() => setReminderTarget(null)}
          onDone={() => void loadData(true)}
          onInvite={() => {
            setReminderTarget(null);
            setInviteOpen(true);
          }}
        />
      )}

      {inviteOpen && user.invite_link && (
        <InviteModal inviteLink={user.invite_link} onClose={() => setInviteOpen(false)} />
      )}

      {selectedCarForDetailId && (
        <CarDetailModal
          carId={selectedCarForDetailId}
          inviteLink={user.invite_link}
          refreshTrigger={detailRefreshTrigger}
          onClose={() => setSelectedCarForDetailId(null)}
          onRentClick={handleRentCar}
          onPaymentClick={handleOpenSchedulePayment}
          onRefreshParent={handlePaymentSuccess}
        />
      )}
    </main>
  );
}
