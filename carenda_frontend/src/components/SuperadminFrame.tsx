"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { CreditCard, LayoutDashboard, User as UserIcon, Users } from "lucide-react";
import { getBootstrap } from "@/lib/api";
import { homePath } from "@/lib/identity";
import { User } from "@/types/fleet";
import { CarendaSkeleton } from "@/components/CarendaSkeleton";
import { LoadError } from "@/components/ui/LoadError";
import { TabBar } from "@/components/ui/TabBar";

const PAGES = [
  { id: "/superadmin", label: "Asosiy", icon: LayoutDashboard },
  { id: "/superadmin/lessors", label: "Arendatorlar", icon: Users },
  { id: "/superadmin/settings", label: "Tarif", icon: CreditCard },
  { id: "/superadmin/profile", label: "Profil", icon: UserIcon },
];

const SuperadminContext = createContext<User | null>(null);

/** The superadmin who is signed in; for the pages inside the frame. */
export const useSuperadmin = () => useContext(SuperadminContext);

/** What all superadmin pages stand in: the check of who came, and the menu. */
export function SuperadminFrame({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const path = usePathname().replace(/\/$/, "");
  const [user, setUser] = useState<User | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [attempt, setAttempt] = useState(0);

  // Which way the pages slide; null for the first one, which has nowhere to come from
  const index = PAGES.findIndex((page) => page.id === path);
  const [way, setWay] = useState<{ index: number; back: boolean | null }>({ index, back: null });
  if (index !== way.index) setWay({ index, back: index < way.index });

  useEffect(() => {
    let isMounted = true;
    // Promise chain (not async/await) so every setState runs in a callback.
    getBootstrap({ forceRefresh: true })
      .then(({ me }) => {
        if (!isMounted) return;
        const home = me?.is_onboarded ? homePath(me) : "/login";
        // Everybody else goes to their own page; the loading screen stays until then
        if (home === "/superadmin") setUser(me);
        else router.replace(home);
      })
      .catch((err: unknown) => {
        // A failed request says nothing about who it is: stay here and offer a retry
        if (isMounted) setLoadError(err);
      });
    return () => {
      isMounted = false;
    };
  }, [router, attempt]);

  if (loadError !== null) {
    return (
      <LoadError
        fullScreen
        error={loadError}
        onRetry={() => {
          setLoadError(null);
          setAttempt((n) => n + 1);
        }}
      />
    );
  }
  if (!user) return <CarendaSkeleton />;

  return (
    <SuperadminContext value={user}>
      <main className="relative mx-auto min-h-app w-full max-w-md overflow-x-hidden bg-page px-3.5 pt-4 pb-[calc(7rem+var(--safe-bottom))] text-ink sm:max-w-3xl">
        <div
          key={path}
          style={{ "--from": way.back ? "-18px" : "18px" } as React.CSSProperties}
          className={way.back === null ? "enter" : "animate-page"}
        >
          {children}
        </div>
        <TabBar items={PAGES} value={path} />
      </main>
    </SuperadminContext>
  );
}
