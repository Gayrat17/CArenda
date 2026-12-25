"use client";

import React, { useState } from "react";
import { ChevronRight, History, LogOut } from "lucide-react";
import { logout } from "@/lib/api";
import { showPhone } from "@/lib/utils";
import { ActionsJournal } from "@/components/ActionsJournal";
import { useSuperadmin } from "@/components/SuperadminFrame";
import { Button } from "@/components/ui/Button";
import { Card, TapCard } from "@/components/ui/Card";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Fact, Facts } from "@/components/ui/Facts";
import { PageHeader } from "@/components/ui/PageHeader";
import { Presence } from "@/components/ui/Presence";

export default function SuperadminProfilePage() {
  const user = useSuperadmin();
  const [journalOpen, setJournalOpen] = useState(false);
  const [logoutOpen, setLogoutOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);

  return (
    <>
      <PageHeader title="Profil" subtitle="Superadmin hisobi" />

      <div className="space-y-3">
        <Card className="p-4">
          <h2 className="text-[17px] leading-tight font-bold break-words capitalize">
            {user?.full_name || user?.username || "Superadmin"}
          </h2>
          <Facts className="mt-3 border-t border-line pt-3">
            <Fact label="Rol">Superadmin</Fact>
            {user?.phone && <Fact label="Telefon">{showPhone(user.phone)}</Fact>}
            {user?.username && <Fact label="Telegram">@{user.username}</Fact>}
            {user?.telegram_id && <Fact label="Telegram ID">{user.telegram_id}</Fact>}
          </Facts>
        </Card>

        <TapCard onClick={() => setJournalOpen(true)} className="p-4">
          <span className="flex items-center gap-3">
            <History className="size-5 shrink-0 text-brand-ink" aria-hidden="true" />
            <span className="min-w-0 flex-1">
              <span className="block font-semibold">Amallar jurnali</span>
              <span className="block text-sm text-mute">Kim, qachon va nima qilgani</span>
            </span>
            <ChevronRight className="size-5 shrink-0 text-mute" aria-hidden="true" />
          </span>
        </TapCard>

        <Button look="danger" size="l" wide icon={LogOut} onClick={() => setLogoutOpen(true)}>
          Hisobdan chiqish
        </Button>
      </div>

      <Presence>{journalOpen && <ActionsJournal onClose={() => setJournalOpen(false)} />}</Presence>

      <Presence>
        {logoutOpen && (
          <ConfirmSheet
            title="Hisobdan chiqasizmi?"
            text="Keyin shu Telegram hisobingiz bilan qayta kira olasiz."
            confirmLabel="Chiqish"
            look="danger"
            busy={loggingOut}
            onConfirm={() => {
              // It clears the storage and opens /login by itself; it never fails
              setLoggingOut(true);
              void logout();
            }}
            onClose={() => setLogoutOpen(false)}
          />
        )}
      </Presence>
    </>
  );
}
