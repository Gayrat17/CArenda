"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { ChevronRight, LogOut } from "lucide-react";
import { User as UserType } from "@/types/fleet";
import { logout, updateMe } from "@/lib/api";
import { formatDate, formatPercent, getLocalDateString, parsePercent } from "@/lib/utils";
import { resolveUserIdentity } from "@/lib/identity";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { MerchantSettingsCard } from "@/components/MerchantSettingsCard";
import { InviteLinkCard } from "@/components/InviteLinkCard";
import { RemindersCard } from "@/components/RemindersCard";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, TapCard } from "@/components/ui/Card";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Fact, Facts } from "@/components/ui/Facts";
import { Field, Input, InputWithSign } from "@/components/ui/Field";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { Presence } from "@/components/ui/Presence";

interface SettingsTabProps {
  user: UserType | null;
  activeContractsCount: number;
  onRefreshUser: (updatedUser?: UserType) => void;
}

export function SettingsTab({ user, activeContractsCount, onRefreshUser }: SettingsTabProps) {
  const router = useRouter();
  const savedName = user?.full_name || "";
  const savedPercent = user ? formatPercent(user.default_annual_percent) : "";
  const [fullName, setFullName] = useState(savedName);
  const [defaultPercent, setDefaultPercent] = useState(savedPercent);
  const { run, stateOf, error, setError } = useAction<"save">();

  // Logout state
  const [showLogoutConfirm, setShowLogoutConfirm] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);

  const identity = resolveUserIdentity(user);

  // Follow the saved values only when they change (adjusted during render, not in an effect):
  // the app reloads the user whenever one returns to it, and what is being typed must stay.
  const [prevName, setPrevName] = useState(savedName);
  if (savedName !== prevName) {
    setPrevName(savedName);
    setFullName(savedName);
  }
  const [prevPercent, setPrevPercent] = useState(savedPercent);
  if (savedPercent !== prevPercent) {
    setPrevPercent(savedPercent);
    setDefaultPercent(savedPercent);
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    // The form is noValidate, so the fields are checked here
    if (!fullName.trim()) {
      setError("Ismingizni kiriting.");
      return;
    }
    // 0 is a valid rate, so only an empty or non-numeric field counts as missing
    const percent = parsePercent(defaultPercent);
    if (percent === null) {
      setError(
        defaultPercent.trim()
          ? "Yillik foizni 0 dan 100 gacha son bilan kiriting."
          : "Yillik foizni kiriting (0 bo'lishi ham mumkin)."
      );
      return;
    }

    void run("save", {
      request: () => updateMe({ full_name: fullName.trim(), default_annual_percent: percent }),
      onDone: (updated) => {
        notify("Sozlamalar saqlandi", "success");
        onRefreshUser(updated);
      },
      fallback: "Sozlamalarni saqlashda xatolik.",
    });
  };

  const presetPercents = ["15", "20", "25", "30"];
  const isArendator = user?.role === "arendator" || user?.role === "owner";
  const [planTone, planState] = user?.is_frozen
    ? (["debt", "Muzlatilgan"] as const)
    : user?.is_subscription_active
      ? (["paid", "Faol"] as const)
      : (["debt", "Muddati tugagan"] as const);
  // The server sends UTC: near midnight its date is not the local one
  const expiresOn = user?.expires_at ? getLocalDateString(new Date(user.expires_at)) : null;
  const isOver = expiresOn !== null && expiresOn < getLocalDateString();

  return (
    <>
      <PageHeader title="Sozlamalar" subtitle="Profil, tarif va to'lov sozlamalari" />

      <div className="space-y-3">
        <Card className="p-4">
          <h2 className="text-[17px] leading-tight font-bold break-words">{identity.fullName}</h2>
          <div className="mt-1 text-sm text-mute">
            <p className="flex flex-wrap items-center gap-x-1.5">
              <span>Arendator</span>
              {identity.username && (
                <>
                  <span aria-hidden="true">·</span>
                  <a
                    href={`https://t.me/${identity.username}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    title="Telegram profili"
                    className="inline-flex min-h-9 items-center font-semibold break-all text-brand-ink"
                  >
                    @{identity.username}
                  </a>
                </>
              )}
            </p>
            {identity.phone && <p className="num">{identity.phone}</p>}
            {identity.telegramId && <p className="num">ID: {identity.telegramId}</p>}
          </div>
        </Card>

        <TapCard onClick={() => router.push("/subscription")} title="Tariflar va obuna" className="p-4">
          <span className="flex items-center gap-3">
            <span className="min-w-0 flex-1">
              <span className="block text-sm text-mute">Tarif</span>
              <b className="block text-[17px] leading-tight font-bold">
                {user?.plan === "standard" ? "Standart" : "Free"}
              </b>
            </span>
            <Badge tone={planTone}>{planState}</Badge>
            <ChevronRight className="size-5 shrink-0 text-mute" aria-hidden="true" />
          </span>
          <Facts className="mt-3 border-t border-line pt-3">
            <Fact label="Shartnomalar">
              {user?.plan === "standard"
                ? `${activeContractsCount} ta, cheksiz`
                : `${activeContractsCount} / ${user?.free_max_contracts ?? 3} ta`}
            </Fact>
            {expiresOn && (
              <Fact label={isOver ? "Tugagan sana" : "Amal qiladi"}>
                {formatDate(expiresOn)}
                {!isOver && " gacha"}
              </Fact>
            )}
          </Facts>
        </TapCard>

        {isArendator && user?.invite_link && (
          <Card className="p-4">
            <InviteLinkCard
              inviteLink={user.invite_link}
              title="Ijarachi taklif qilish"
              description={
                "Havolani ijarachiga yuboring: ochishi bilan u sizga bog'lanadi. " +
                "QR kod va havolani yangilash botdagi «Ijarachi taklif qilish» tugmasida."
              }
            />
          </Card>
        )}

        {isArendator && user?.reminders && <RemindersCard reminders={user.reminders} onSaved={onRefreshUser} />}

        {/* Click / Payme cashbox for renters' online payments */}
        {isArendator && <MerchantSettingsCard />}

        <form noValidate onSubmit={handleSubmit}>
          <Card className="space-y-4 p-4">
            <Field label="To'liq ism">
              <Input
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Jamshid Karimov"
              />
            </Field>

            <Field
              label="Telefon raqami"
              hint={
                "Raqam ro'yxatdan o'tishda kiritilgan va xavfsizlik uchun bu yerda o'zgartirilmaydi. " +
                "O'zgartirish kerak bo'lsa, qo'llab-quvvatlash xizmatiga yozing."
              }
            >
              <Input
                type="text"
                readOnly
                disabled
                value={identity.phone ?? "Kiritilmagan"}
                className="num"
              />
            </Field>

            <Field
              label="Odatiy yillik foiz"
              hint="Yangi shartnoma shu foiz bilan boshlanadi; har birida uni o'zgartirish mumkin."
            >
              <InputWithSign
                after="%"
                type="text"
                inputMode="decimal"
                maxLength={5}
                value={defaultPercent}
                onChange={(e) => setDefaultPercent(e.target.value)}
                className="num"
              />
              <div className="mt-2 grid grid-cols-4 gap-2">
                {presetPercents.map((p) => {
                  const chosen = parsePercent(defaultPercent) === Number(p);
                  return (
                    <Button
                      key={p}
                      size="s"
                      look={chosen ? "second" : "soft"}
                      aria-pressed={chosen}
                      onClick={() => setDefaultPercent(p)}
                      className="num px-1!"
                    >
                      {p}%
                    </Button>
                  );
                })}
              </div>
            </Field>

            {error && <Notice tone="debt">{error}</Notice>}

            <Button type="submit" look="main" size="l" wide state={stateOf("save")} doneLabel="Saqlandi">
              Saqlash
            </Button>
          </Card>
        </form>

        <Button look="danger" size="l" wide icon={LogOut} onClick={() => setShowLogoutConfirm(true)}>
          Hisobdan chiqish
        </Button>
      </div>

      <Presence>
        {showLogoutConfirm && (
          <ConfirmSheet
            title="Hisobdan chiqasizmi?"
            text="Keyin shu Telegram hisobingiz bilan qayta kira olasiz."
            confirmLabel="Chiqish"
            look="danger"
            busy={loggingOut}
            onConfirm={async () => {
              setLoggingOut(true);
              await logout();
            }}
            onClose={() => setShowLogoutConfirm(false)}
          />
        )}
      </Presence>
    </>
  );
}
