"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Car, Check, KeyRound, Phone, User } from "lucide-react";
import { ApiError, completeOnboarding, getBootstrap, getMe, switchRole } from "@/lib/api";
import { cx } from "@/lib/cx";
import { homePath, resolveUserIdentity } from "@/lib/identity";
import { useAction } from "@/lib/useAction";
import { useBackButton } from "@/lib/useBackButton";
import { useIsClient } from "@/lib/useIsClient";
import { useRefreshOnReturn } from "@/lib/useRefreshOnReturn";
import { formatUzbekPhone } from "@/lib/utils";
import { User as Account } from "@/types/fleet";
import { Button } from "@/components/ui/Button";
import { Card, TapCard } from "@/components/ui/Card";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Field, Input } from "@/components/ui/Field";
import { LoadError } from "@/components/ui/LoadError";
import { Notice } from "@/components/ui/Notice";
import { Page } from "@/components/ui/Page";
import { PageHeader } from "@/components/ui/PageHeader";
import { Presence } from "@/components/ui/Presence";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { WelcomeOnboarding } from "@/components/WelcomeOnboarding";

type Role = "arendator" | "ijarachi";

const ROLES = [
  {
    id: "arendator" as Role,
    icon: KeyRound,
    name: "Arendator",
    text: "Mashinalarim bor, ularni ijaraga beraman: shartnoma tuzaman va to'lovlarni qabul qilaman.",
  },
  {
    id: "ijarachi" as Role,
    icon: User,
    name: "Ijarachi",
    text: "Mashinani ijaraga olaman va to'lovlarimni kuzataman. Bog'lanish uchun arendator Telegramda taklif havolasini yuboradi.",
  },
];

interface LoginClientEnv {
  onboardingSeen: boolean;
  explicitLoggedOut: boolean;
  hasTelegramContact: boolean;
  telegramFullName: string;
}

interface ContactApi {
  requestContact?: (callback: (sent: boolean) => void) => void;
}

const contactApi = () => window.Telegram?.WebApp as ContactApi | undefined;

/** Reads browser/Telegram state once on the client. Not called during SSR. */
function readLoginClientEnv(): LoginClientEnv {
  const explicitLoggedOut =
    window.location.search.includes("logged_out=1") ||
    window.sessionStorage.getItem("carenda_logged_out") === "true";
  const tgUser = window.Telegram?.WebApp?.initDataUnsafe?.user;
  const telegramFullName = tgUser
    ? [tgUser.first_name, tgUser.last_name].filter(Boolean).join(" ") || tgUser.username || ""
    : "";
  return {
    onboardingSeen: window.localStorage.getItem("carenda_onboarding_seen") === "true",
    explicitLoggedOut,
    hasTelegramContact: typeof contactApi()?.requestContact === "function",
    telegramFullName,
  };
}

/** After the contact was sent to the bot: waits until the server has the number. */
async function waitForPhone(): Promise<string> {
  for (let attempt = 0; attempt < 5; attempt++) {
    await new Promise((resolve) => setTimeout(resolve, attempt === 0 ? 500 : 1000));
    const me = await getMe({ forceRefresh: true }).catch(() => null);
    const phone = (me?.phone || me?.phone_number || "").trim();
    if (phone) return phone;
  }
  return "";
}

/** Registers the user; an answer lost on the way does not count as a failure. */
async function register(role: Role, phone: string, fullName: string): Promise<Account> {
  try {
    return await completeOnboarding({ role, phone_number: phone, full_name: fullName.trim() || undefined });
  } catch (err) {
    // Registered meanwhile: in the bot, or by a first try whose answer was lost.
    if (err instanceof ApiError && err.status === 400) {
      const boot = await getBootstrap({ forceRefresh: true }).catch(() => null);
      if (boot?.me?.is_onboarded) return boot.me;
    }
    throw err;
  }
}

interface PhoneStepProps {
  role: Role;
  telegramFullName: string;
  hasTelegramContact: boolean;
  onBack: () => void;
  onRegistered: (me: Account) => void;
}

function PhoneStep({ role, telegramFullName, hasTelegramContact, onBack, onRegistered }: PhoneStepProps) {
  const [phone, setPhone] = useState("+998 ");
  // null = untouched: prefill with the Telegram profile name.
  const [nameInput, setNameInput] = useState<string | null>(null);
  const fullName = nameInput ?? telegramFullName;
  const [requestingContact, setRequestingContact] = useState(false);
  const [phoneError, setPhoneError] = useState<string | null>(null);
  const { run, stateOf, busy, error, setError } = useAction<"register">();
  useBackButton(onBack);

  const submit = (phoneToSubmit: string) =>
    void run("register", {
      request: () => register(role, phoneToSubmit, fullName),
      onDone: onRegistered,
      fallback: "Ro'yxatdan o'tib bo'lmadi. Qaytadan urinib ko'ring.",
    });

  const handleTelegramContact = () => {
    setRequestingContact(true);
    setError(null);
    setPhoneError(null);
    contactApi()?.requestContact?.(async (sent) => {
      const received = sent ? await waitForPhone() : "";
      setRequestingContact(false);
      if (received) {
        setPhone(formatUzbekPhone(received, false));
        submit(received);
      } else {
        setError(
          sent
            ? "Raqamingiz hali yetib kelmadi. Uni quyidagi maydonga o'zingiz yozing."
            : "Raqam yuborilmadi. Uni quyidagi maydonga o'zingiz yozing."
        );
      }
    });
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (phone.replace(/\D/g, "").length < 12) {
      setPhoneError("Raqamni to'liq yozing, masalan +998 90 123 45 67.");
      return;
    }
    submit(phone);
  };

  return (
    <div className="flex flex-1 animate-page flex-col">
      <PageHeader
        title="Telefon raqamingiz"
        subtitle={`${ROLES.find(({ id }) => id === role)?.name} sifatida ro'yxatdan o'tyapsiz`}
        onBack={onBack}
      />
      <p className="mb-4 px-0.5 text-[15px] leading-relaxed text-mute">
        Hisobingiz va to&apos;lov eslatmalari shu raqamga bog&apos;lanadi.
      </p>

      <form noValidate onSubmit={handleSubmit}>
        {error && (
          <Notice tone="debt" className="mb-3">
            {error}
          </Notice>
        )}
        {hasTelegramContact && (
          <>
            <Button
              look="main"
              size="l"
              wide
              icon={Phone}
              state={requestingContact ? "busy" : undefined}
              disabled={busy}
              onClick={handleTelegramContact}
            >
              Telegramdagi raqamni yuborish
            </Button>
            <p className="my-4 flex items-center gap-3 text-sm text-mute before:h-px before:flex-1 before:bg-line after:h-px after:flex-1 after:bg-line">
              yoki o&apos;zingiz yozing
            </p>
          </>
        )}
        <Card className="space-y-4 p-4">
          <Field label="Telefon raqami" error={phoneError}>
            <Input
              type="tel"
              autoComplete="tel"
              value={phone}
              onChange={(e) => {
                setPhone(formatUzbekPhone(e.target.value, false));
                setPhoneError(null);
              }}
              placeholder="+998 90 123 45 67"
              className="num"
            />
          </Field>
          <Field label="Ism va familiya (ixtiyoriy)">
            <Input
              autoComplete="name"
              value={fullName}
              onChange={(e) => setNameInput(e.target.value)}
              placeholder="Alisher Karimov"
            />
          </Field>
          <Button
            type="submit"
            look={hasTelegramContact ? "second" : "main"}
            size="l"
            wide
            state={stateOf("register")}
            doneLabel="Tayyor"
            disabled={requestingContact}
          >
            Ro&apos;yxatdan o&apos;tish
          </Button>
        </Card>
      </form>
    </div>
  );
}

export default function LoginPage() {
  const router = useRouter();

  // Browser/Telegram values are derived on the client instead of copied into state from
  // a mount effect; isClient keeps the first render identical to the server HTML.
  const isClient = useIsClient();
  const clientEnv = useMemo(() => (isClient ? readLoginClientEnv() : null), [isClient]);
  // null = not chosen yet: show the slides unless they were seen or the user just logged out.
  const [slidesChoice, setSlidesChoice] = useState<boolean | null>(null);
  const showSlides =
    slidesChoice ?? (clientEnv ? !clientEnv.onboardingSeen && !clientEnv.explicitLoggedOut : false);

  // The registered account behind this Telegram user; null when there is none yet,
  // undefined until the server has answered.
  const [account, setAccount] = useState<Account | null | undefined>(undefined);
  const [accountError, setAccountError] = useState<unknown>(null);
  const [retrying, setRetrying] = useState(false);

  const [roleSwitchOpen, setRoleSwitchOpen] = useState(false);
  const roleSwitch = useAction<"switch">();

  const [step, setStep] = useState<"role" | "phone">("role");
  const [selectedRole, setSelectedRole] = useState<Role | null>(null);

  const enter = useCallback(
    (me: Account) => {
      window.sessionStorage.removeItem("carenda_logged_out");
      router.replace(homePath(me));
    },
    [router]
  );

  // A registered user goes straight to their home page. After a logout the account is only
  // offered: registering again is refused by the server, so there must be a way back in.
  const checkAccount = useCallback(() => {
    getBootstrap({ forceRefresh: true })
      .then(({ me }) => {
        setAccountError(null);
        if (!me?.is_onboarded) setAccount(null);
        else if (readLoginClientEnv().explicitLoggedOut) setAccount(me);
        else enter(me);
      })
      .catch((err: unknown) => setAccountError(err))
      .finally(() => setRetrying(false));
  }, [enter]);

  useEffect(() => {
    checkAccount();
  }, [checkAccount]);

  // Opening an invite link registers a renter in the bot while this page may stay open
  useRefreshOnReturn(checkAccount, { enabled: selectedRole === null });

  const handleSwitchRole = () =>
    void roleSwitch.run("switch", {
      request: () => switchRole(),
      onDone: () => {
        setRoleSwitchOpen(false);
        setAccount(null);
      },
      fallback: "Rolni almashtirib bo'lmadi.",
    });

  const handleSlidesDone = () => {
    window.localStorage.setItem("carenda_onboarding_seen", "true");
    setSlidesChoice(false);
  };

  // The form is for new people only: after a logout wait until the server says who this is.
  const showForm = clientEnv !== null && (!clientEnv.explicitLoggedOut || account === null);
  const identity = account ? resolveUserIdentity(account) : null;
  const accountHome = account ? homePath(account) : null;
  const roleName =
    accountHome === "/superadmin" ? "Superadmin" : accountHome === "/client" ? "Ijarachi" : "Arendator";

  if (isClient && showSlides) return <WelcomeOnboarding onComplete={handleSlidesDone} />;

  if (showForm && step === "phone" && selectedRole && clientEnv) {
    return (
      <Page className="flex flex-col">
        <PhoneStep
          role={selectedRole}
          telegramFullName={clientEnv.telegramFullName}
          hasTelegramContact={clientEnv.hasTelegramContact}
          onBack={() => setStep("role")}
          onRegistered={enter}
        />
      </Page>
    );
  }

  return (
    <Page className="flex flex-col">
      <header className="mb-7 flex items-center gap-3 px-0.5 pt-2">
        <span className="grid size-12 shrink-0 place-items-center rounded-control bg-brand text-white">
          <Car className="size-6" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <p className="text-xl leading-tight font-bold tracking-[-.01em]">Carenda</p>
          <p className="text-sm leading-snug text-mute">Mashina ijarasi va to&apos;lovlar hisobi</p>
        </div>
      </header>

      {showForm ? (
        <div className="enter flex flex-1 flex-col">
          <div className="px-0.5">
            <h1 className="text-[25px] leading-[1.2] font-bold tracking-[-.02em]">Rolingizni tanlang</h1>
            <p className="mt-1 text-[15px] text-mute">Carenda sizga nima uchun kerak?</p>
          </div>

          <div role="group" aria-label="Rol" className="mt-4 space-y-3">
            {ROLES.map(({ id, icon: Icon, name, text }) => {
              const isChosen = selectedRole === id;
              return (
                <TapCard
                  key={id}
                  aria-pressed={isChosen}
                  onClick={() => setSelectedRole(id)}
                  className={cx("flex! items-start gap-3 p-4 ring-2 ring-inset", isChosen ? "ring-brand" : "ring-transparent")}
                >
                  <span
                    className={cx(
                      "grid size-11 shrink-0 place-items-center rounded-control transition-colors duration-200",
                      isChosen ? "bg-brand text-white" : "bg-soft text-mute"
                    )}
                  >
                    <Icon className="size-[22px]" aria-hidden="true" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex min-h-6 items-center justify-between gap-2 text-base font-semibold">
                      {name}
                      {isChosen && (
                        <span className="grid size-6 animate-rise place-items-center rounded-full bg-brand text-white">
                          <Check className="size-4" strokeWidth={3} aria-hidden="true" />
                        </span>
                      )}
                    </span>
                    <span className="mt-0.5 block text-sm leading-snug text-mute">{text}</span>
                  </span>
                </TapCard>
              );
            })}
          </div>

          <div className="mt-auto space-y-2 pt-6">
            <Button look="main" size="l" wide disabled={!selectedRole} onClick={() => setStep("phone")}>
              Davom etish
            </Button>
            <Button look="ghost" wide onClick={() => setSlidesChoice(true)}>
              Carenda haqida
            </Button>
          </div>
        </div>
      ) : account && identity ? (
        // After a logout: the account that can be opened again
        <div className="enter">
          <div className="px-0.5">
            <h1 className="text-[25px] leading-[1.2] font-bold tracking-[-.02em]">Hisobdan chiqdingiz</h1>
            <p className="mt-1 text-[15px] leading-relaxed text-mute">
              Hisobingiz Telegramga bog&apos;langan, qayta kirish uchun parol kerak emas.
            </p>
          </div>
          <Card className="mt-4 p-4">
            <div className="flex items-center gap-3">
              <span className="grid size-11 shrink-0 place-items-center rounded-control bg-brand-soft text-brand-ink">
                {accountHome === "/client" ? (
                  <User className="size-[22px]" aria-hidden="true" />
                ) : (
                  <KeyRound className="size-[22px]" aria-hidden="true" />
                )}
              </span>
              <div className="min-w-0">
                <p className="truncate text-[17px] leading-tight font-bold">{identity.fullName}</p>
                <p className="mt-0.5 truncate text-sm text-mute">
                  {[roleName, identity.phone].filter(Boolean).join(" · ")}
                </p>
              </div>
            </div>
            <Button look="main" size="l" wide className="mt-4" onClick={() => enter(account)}>
              Qayta kirish
            </Button>
            {accountHome !== "/superadmin" && (
              <Button
                wide
                className="mt-2"
                onClick={() => {
                  roleSwitch.setError(null);
                  setRoleSwitchOpen(true);
                }}
              >
                Rolni almashtirish
              </Button>
            )}
          </Card>
        </div>
      ) : accountError !== null ? (
        <LoadError
          error={accountError}
          busy={retrying}
          onRetry={() => {
            setRetrying(true);
            checkAccount();
          }}
        />
      ) : (
        <Loading label="Hisobingiz tekshirilmoqda">
          <Skeleton className="h-8 w-2/3" small />
          <Skeleton className="h-44" />
        </Loading>
      )}

      <Presence>
        {roleSwitchOpen && (
          <ConfirmSheet
            title="Rolni almashtirasizmi?"
            text="Hozirgi rolingiz bekor qilinadi va ro'yxatdan qaytadan o'tasiz. Shartnoma va to'lovlar o'chmaydi."
            confirmLabel="Almashtirish"
            busy={roleSwitch.busy}
            error={roleSwitch.error}
            onConfirm={handleSwitchRole}
            onClose={() => setRoleSwitchOpen(false)}
          />
        )}
      </Presence>
    </Page>
  );
}
