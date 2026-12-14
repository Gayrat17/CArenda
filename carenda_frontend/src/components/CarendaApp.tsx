"use client";

import React, { useEffect, useState, useCallback, useMemo, useRef } from "react";
import { useRouter } from "next/navigation";
import { getBootstrap, getCachedBootstrapSync, getDrivers } from "@/lib/api";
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
import { CarDetailModal } from "@/components/CarDetailModal";
import { CarendaSkeleton } from "@/components/CarendaSkeleton";
import { RefreshCw, WifiOff } from "lucide-react";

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
  const [drivers, setDrivers] = useState<Driver[]>([]);
  const [loading, setLoading] = useState<boolean>(() => !cachedBoot?.me?.is_onboarded);
  // Bootstrap yuklanmadi va ko'rsatish uchun keshdagi ma'lumot ham yo'q
  const [loadFailed, setLoadFailed] = useState(false);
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
  }
  const [activePaymentTarget, setActivePaymentTarget] = useState<PaymentTargetModal | null>(null);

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
        setLoadFailed(false);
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
        getDrivers({ forceRefresh }).then(setDrivers).catch(() => {});
      })
      .catch((err) => {
        console.error("Failed to load platform data via bootstrap:", err);
        // Keshdagi foydalanuvchi bo'lsa, eski ma'lumot ko'rsatilaveradi; aks holda
        // skeleton abadiy aylanib qolmasligi uchun xato ekrani chiqadi.
        if (!userRef.current) setLoadFailed(true);
      })
      .finally(() => {
        setLoading(false);
      });
  }, [router]);

  useEffect(() => {
    // Notify Telegram Mini App environment
    if (typeof window !== "undefined" && window.Telegram?.WebApp) {
      window.Telegram.WebApp.ready?.();
      window.Telegram.WebApp.expand?.();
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
    });
  };

  // Rent car action from CarDetailModal
  const handleRentCar = (carDetail: { id: number; default_price: string }) => {
    const matched = cars.find((c) => c.id === carDetail.id);
    if (matched) {
      setSelectedCarForRent(matched);
      setActiveTab("contract");
    }
  };

  // Contract created successfully
  const handleContractCreated = (carId: number) => {
    loadData(true);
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
    return (
      <main className="min-h-screen flex flex-col items-center justify-center gap-4 px-6 text-center bg-slate-50 text-slate-900">
        <div className="w-14 h-14 rounded-2xl bg-rose-50 text-rose-600 flex items-center justify-center">
          <WifiOff className="w-7 h-7" aria-hidden="true" />
        </div>
        <div className="space-y-1">
          <h1 className="text-base font-bold">Ma&apos;lumotlarni yuklab bo&apos;lmadi</h1>
          <p className="text-sm text-slate-500">
            Internet aloqasini tekshirib, qaytadan urinib ko&apos;ring.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setLoadFailed(false);
            setLoading(true);
            loadData(true);
          }}
          className="inline-flex items-center gap-2 py-3 px-5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-bold text-sm transition active:scale-95"
        >
          <RefreshCw className="w-4 h-4" aria-hidden="true" />
          Qayta urinish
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
    <main className="w-full max-w-md mx-auto min-h-screen bg-slate-50 text-slate-900 pb-[calc(6rem+var(--safe-bottom))] px-4 pt-[calc(1rem+var(--safe-top))] relative overflow-x-hidden">
      {/* Active Tab View */}
      {activeTab === "dashboard" && (
        <DashboardTab
          user={user}
          dashboard={dashboard}
          onPaymentClick={handleOpenOverduePayment}
          onRefresh={loadData}
          onNavigateTab={setActiveTab}
          onOpenContracts={(filter) => {
            setContractsFilter(filter);
            setActiveTab("cars");
          }}
        />
      )}

      {activeTab === "cars" && (
        <CarsTab
          key={contractsFilter}
          initialFilter={contractsFilter}
          closedContractsCount={dashboard?.completed_contracts_count || 0}
          cars={cars}
          loading={loading}
          overdueContractIds={overdueContractIds}
          onNavigateTab={setActiveTab}
          onSelectCar={(id) => setSelectedCarForDetailId(id)}
        />
      )}

      {activeTab === "contract" && (
        <ContractTab
          user={user}
          cars={cars}
          drivers={drivers}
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
          if (tab !== "contract") {
            setSelectedCarForRent(null);
          }
          setContractsFilter("all");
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

      {selectedCarForDetailId && (
        <CarDetailModal
          carId={selectedCarForDetailId}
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
