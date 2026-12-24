"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import {
  CalculateResponse,
  CarListItem,
  CreateContractPayload,
  Driver,
  User as UserType,
} from "@/types/fleet";
import { calculateContractPreview, createContract } from "@/lib/api";
import { useAction } from "@/lib/useAction";
import { UzbekLicensePlateInput } from "@/components/UzbekLicensePlateInput";
import { InviteLinkCard } from "@/components/InviteLinkCard";
import { ContractPreview } from "@/components/ContractPreview";
import { LimitModal } from "@/components/LimitModal";
import { readTerms, TermsFields, TermsTotals, type TermsDraft } from "@/components/TermsFields";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Field, Input, Select } from "@/components/ui/Field";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { Presence } from "@/components/ui/Presence";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { formatPercent, getLocalDateString, getUzbekPlateInfo, moneyField, showPhone } from "@/lib/utils";

interface ContractTabProps {
  user: UserType | null;
  cars: CarListItem[];
  drivers: Driver[] | null;
  driversFailed: boolean;
  onReloadDrivers: () => void;
  selectedCarForRent?: CarListItem | null;
  onSuccess: (carId: number) => void;
  onNavigateCars: () => void;
}

// Stable, so it runs once per message: the form is long, and the keyboard's «Go» submits it too.
const scrollToMessage = (element: HTMLElement | null) => {
  element?.scrollIntoView({ block: "center", behavior: "smooth" });
};

export function ContractTab({
  user,
  cars,
  drivers,
  driversFailed,
  onReloadDrivers,
  selectedCarForRent,
  onSuccess,
  onNavigateCars,
}: ContractTabProps) {
  const router = useRouter();
  const availableCars = cars.filter((c) => c.status === "available");

  // Subscription Limit Protection
  const isFreePlan = user?.plan !== "standard";
  const activeContractsCount = cars.filter((c) => Boolean(c.active_contract_summary)).length;
  const maxContracts = user?.free_max_contracts ?? 3;
  const isContractLimitHit = isFreePlan && activeContractsCount >= maxContracts;
  // The car limit only blocks adding a new car: a free car already in the fleet can still be rented.
  const isCarLimitHit = user?.can_add_car === false && availableCars.length === 0;
  const contractLimitReason =
    `Free tarif limiti tugadi (maksimum ${maxContracts} ta shartnoma). ` +
    "Davom etish uchun Standart tarifga o'ting.";
  const carLimitReason =
    `Tarif bo'yicha mashinalar limiti to'lgan (${user?.cars_count ?? 0} / ${user?.cars_limit ?? 0}). ` +
    "Davom etish uchun Standart tarifga o'ting.";
  const isLimitHit =
    isContractLimitHit ||
    isCarLimitHit ||
    user?.is_frozen ||
    user?.is_subscription_active === false;

  const autoLimitReason = user?.is_frozen
    ? "Hisobingiz muzlatilgan. Qayta ochish uchun administrator bilan bog'laning."
    : user?.is_subscription_active === false
      ? "Obuna muddatingiz tugagan. Yangi shartnoma tuzish uchun Standart tarifga o'ting."
      : isContractLimitHit
        ? contractLimitReason
        : isCarLimitHit
          ? carLimitReason
          : "";
  // Changes whenever the limit is (re)hit for a different reason; "" when not hit.
  const limitKey = isLimitHit ? autoLimitReason || "limit" : "";

  const [showLimitModal, setShowLimitModal] = useState(Boolean(limitKey));
  const [limitModalReason, setLimitModalReason] = useState(autoLimitReason);
  // Open the modal when the limit is hit, adjusting state during render instead of in
  // an effect (https://react.dev/learn/you-might-not-need-an-effect#adjusting-some-state-when-a-prop-changes).
  const [prevLimitKey, setPrevLimitKey] = useState(limitKey);
  if (limitKey !== prevLimitKey) {
    setPrevLimitKey(limitKey);
    if (limitKey) {
      if (autoLimitReason) setLimitModalReason(autoLimitReason);
      setShowLimitModal(true);
    }
  }

  // Form State: Car Details
  const [carId, setCarId] = useState<number | "">(
    selectedCarForRent ? selectedCarForRent.id : ""
  );
  const [carName, setCarName] = useState(
    selectedCarForRent ? selectedCarForRent.name : ""
  );
  const [plateNumber, setPlateNumber] = useState(
    selectedCarForRent ? selectedCarForRent.plate_number : ""
  );
  const [carYear, setCarYear] = useState(
    selectedCarForRent?.year ? String(selectedCarForRent.year) : ""
  );
  const [carNotes, setCarNotes] = useState(
    selectedCarForRent?.notes || ""
  );

  // Driver State: only renters connected through the invite link can sign a contract
  const approvedDrivers = (drivers ?? []).filter((d) => d.is_approved);
  const [driverChoice, setDriverChoice] = useState<number | "">("");
  // Derived: a single approved renter is preselected; a choice that left the list counts as empty.
  const driverId: number | "" =
    approvedDrivers.length === 1
      ? approvedDrivers[0].id
      : approvedDrivers.some((d) => d.id === driverChoice)
        ? driverChoice
        : "";
  const renter = approvedDrivers.find((d) => d.id === driverId);

  // Blank by default, apart from what a preselected car already tells
  const [terms, setTerms] = useState<TermsDraft>(() => ({
    carPrice: moneyField(selectedCarForRent?.default_price),
    initialPayment: "",
    annualPercent: formatPercent(user?.default_annual_percent) || "20",
    monthsCount: 12,
    // The local calendar date: in UTC it can still be yesterday
    startDate: getLocalDateString(),
    paymentDay: String(new Date().getDate()),
  }));
  const changeTerms = (change: Partial<TermsDraft>) => setTerms((prev) => ({ ...prev, ...change }));

  // The checked form with the sums counted by the server; null while the form is being filled in.
  const [preview, setPreview] = useState<{
    payload: CreateContractPayload;
    renter: Driver;
    totals: CalculateResponse;
  } | null>(null);
  const [checking, setChecking] = useState(false);

  const { run, busy, error, setError } = useAction<"create">();
  // Submitted without a renter. The message is derived, so it goes away by itself once a
  // renter appears in the list.
  const [renterMissing, setRenterMissing] = useState(false);
  const renterMessage =
    drivers === null
      ? "Ijarachilar ro'yxati hali yuklanmagan. Birozdan so'ng qayta urinib ko'ring."
      : approvedDrivers.length === 0
        ? "Avval ijarachi sizga bog'lanishi kerak. " +
          "Yuqoridagi taklifni unga yuboring: havolani ochishi bilan u ro'yxatda chiqadi."
        : "Iltimos, ijarachini tanlang.";
  // While the window with the sums is open, it shows the message itself
  const submitMessage = preview ? null : (error ?? (renterMissing && !renter ? renterMessage : null));

  const clearCar = () => {
    setCarId("");
    setCarName("");
    setPlateNumber("");
    setCarYear("");
    setCarNotes("");
    changeTerms({ carPrice: "" });
  };

  const fillCar = (car: CarListItem) => {
    setCarId(car.id);
    setCarName(car.name);
    setPlateNumber(car.plate_number);
    setCarYear(car.year ? String(car.year) : "");
    setCarNotes(car.notes || "");
    changeTerms({ carPrice: moneyField(car.default_price) });
  };

  // Sync form when selectedCarForRent changes (adjusted during render, not in an effect)
  const [prevCarForRent, setPrevCarForRent] = useState(selectedCarForRent);
  if (selectedCarForRent !== prevCarForRent) {
    setPrevCarForRent(selectedCarForRent);
    if (selectedCarForRent) fillCar(selectedCarForRent);
  }

  // Sync user default annual percent whenever settings update (adjusted during render)
  const userDefaultPercent = user?.default_annual_percent;
  const [prevDefaultPercent, setPrevDefaultPercent] = useState(userDefaultPercent);
  if (userDefaultPercent !== prevDefaultPercent) {
    setPrevDefaultPercent(userDefaultPercent);
    if (userDefaultPercent !== undefined && userDefaultPercent !== null) {
      changeTerms({ annualPercent: formatPercent(userDefaultPercent) });
    }
  }

  const handleSelectQuickCar = (car: CarListItem) => {
    // Tapping the selected car again clears the form to enter a new one
    if (carId === car.id) clearCar();
    else fillCar(car);
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();

    if (checking) return;
    if (isLimitHit) {
      setLimitModalReason(autoLimitReason);
      setShowLimitModal(true);
      return;
    }

    if (!carId) {
      if (!carName.trim()) {
        setError("Iltimos, mashina nomini kiriting.");
        return;
      }
      if (!plateNumber.trim()) {
        setError("Iltimos, mashina davlat raqamini kiriting.");
        return;
      }
      const plateInfo = getUzbekPlateInfo(plateNumber);
      if (plateInfo.hasRegion && !plateInfo.isRegionValid) {
        setError("Davlat raqamida mavjud bo'lmagan hudud kodi kiritildi.");
        return;
      }
      if (!plateInfo.isValid) {
        setError("Davlat raqami formati noto'g'ri. Namuna: 01 A 777 AA yoki 01 777 AAA");
        return;
      }
    }

    if (carYear && !(/^\d{4}$/.test(carYear) && Number(carYear) >= 1990 && Number(carYear) <= 2099)) {
      setError("Mashina yilini 1990 va 2099 orasida kiriting yoki bo'sh qoldiring.");
      return;
    }

    if (!renter) {
      setError(null);
      setRenterMissing(true);
      return;
    }

    const { terms: ready, error: termsError } = readTerms(terms);
    if (!ready) {
      setError(termsError);
      return;
    }

    const payload: CreateContractPayload = {
      ...(carId ? { car_id: Number(carId) } : {}),
      car_name: carName.trim(),
      plate_number: plateNumber.trim().toUpperCase(),
      car_year: carYear ? parseInt(carYear, 10) : null,
      car_notes: carNotes.trim(),
      driver_id: renter.id,
      ...ready,
    };

    setError(null);
    setChecking(true);
    calculateContractPreview(ready)
      .then((totals) => setPreview({ payload, renter, totals }))
      .catch((err: unknown) =>
        setError(err instanceof Error && err.message ? err.message : "Hisoblashda xatolik. Qayta urinib ko'ring.")
      )
      .finally(() => setChecking(false));
  };

  const handleCreate = (payload: CreateContractPayload) => {
    const fallback = "Shartnoma tuzishda xatolik yuz berdi.";
    void run("create", {
      request: () => createContract(payload),
      onDone: (contract) => onSuccess(contract.car || (carId ? Number(carId) : 0)),
      fallback,
      onError: (err) => {
        const msg = err instanceof Error ? err.message : fallback;
        setError(msg);
        if (
          msg.includes("Free tarif limiti") ||
          msg.includes("muzlatilgan") ||
          msg.includes("Obuna muddati") ||
          msg.includes("Standart tarifga o'ting") ||
          msg.includes("subscription_limit_reached")
        ) {
          setPreview(null);
          setLimitModalReason(msg);
          setShowLimitModal(true);
        }
      },
    });
  };

  return (
    <>
      <PageHeader title="Yangi shartnoma" subtitle="Mashina, ijarachi va to'lov shartlari" />

      <div className="space-y-3">
        {user && isLimitHit && (
          <Notice
            tone="debt"
            reveal={false}
            title={
              user.is_frozen
                ? "Hisobingiz muzlatilgan"
                : user.is_subscription_active === false
                  ? "Obuna muddati tugagan"
                  : isContractLimitHit
                    ? `Free tarif limiti tugagan (${activeContractsCount} / ${maxContracts})`
                    : `Mashinalar limiti to'lgan (${user.cars_count} / ${user.cars_limit})`
            }
            action={
              <Button size="s" look="main" onClick={() => router.push("/subscription")}>
                {user.is_frozen ? "Batafsil" : "Standart tarifga o'tish"}
              </Button>
            }
          >
            {user.is_frozen
              ? "Qayta ochish uchun administrator bilan bog'laning."
              : "Yangi shartnoma qo'shish uchun Standart tarifga o'ting."}
          </Notice>
        )}

        <form noValidate onSubmit={handleSubmit} onChange={() => setError(null)} className="space-y-3">
          <Card className="space-y-3 p-4">
            <div className="flex min-h-9 items-center justify-between gap-2">
              <h2 className="font-semibold">Mashina</h2>
              {carId ? (
                <Button size="s" look="ghost" onClick={clearCar}>
                  Yangi mashina kiritish
                </Button>
              ) : null}
            </div>

            {availableCars.length > 0 && (
              <div>
                <p className="mb-1.5 text-sm text-mute">Bo&apos;sh mashinalaringiz</p>
                <div className="flex flex-wrap gap-2">
                  {availableCars.map((car) => (
                    <Button
                      key={car.id}
                      size="s"
                      look={carId === car.id ? "second" : "soft"}
                      aria-pressed={carId === car.id}
                      onClick={() => handleSelectQuickCar(car)}
                      className="max-w-full py-1.5"
                    >
                      <span className="min-w-0 break-words">
                        {car.name} · <span className="num">{car.plate_number}</span>
                      </span>
                    </Button>
                  ))}
                </div>
              </div>
            )}

            <Field label="Mashina nomi">
              <Input
                type="text"
                value={carName}
                onChange={(e) => {
                  setCarName(e.target.value);
                  if (carId) setCarId("");
                }}
                placeholder="Chevrolet Cobalt"
              />
            </Field>

            <Field label="Davlat raqami">
              <UzbekLicensePlateInput
                value={plateNumber}
                onChange={(formatted) => {
                  setPlateNumber(formatted);
                  if (carId) setCarId("");
                }}
              />
            </Field>

            <div className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-2">
              <Field label="Yili (ixtiyoriy)">
                <Input
                  type="text"
                  inputMode="numeric"
                  maxLength={4}
                  value={carYear}
                  onChange={(e) => {
                    setCarYear(e.target.value);
                    if (carId) setCarId("");
                  }}
                  placeholder="2023"
                  className="num"
                />
              </Field>
              <Field label="Izoh (ixtiyoriy)">
                <Input
                  type="text"
                  value={carNotes}
                  onChange={(e) => {
                    setCarNotes(e.target.value);
                    if (carId) setCarId("");
                  }}
                  placeholder="Oq rang, gaz"
                />
              </Field>
            </div>
          </Card>

          <Card className="space-y-3 p-4">
            <h2 className="font-semibold">Ijarachi</h2>

            {drivers === null && !driversFailed ? (
              <Loading label="Ijarachilar ro'yxati yuklanmoqda">
                <Skeleton className="h-12" small />
              </Loading>
            ) : drivers === null ? (
              <Notice
                tone="debt"
                reveal={false}
                action={
                  <Button size="s" look="main" onClick={onReloadDrivers}>
                    Qayta urinish
                  </Button>
                }
              >
                Ijarachilar ro&apos;yxatini yuklab bo&apos;lmadi. Internetni tekshirib, qayta urinib ko&apos;ring.
              </Notice>
            ) : approvedDrivers.length === 0 ? (
              <>
                <Notice tone="warn">
                  Bog&apos;langan ijarachi yo&apos;q. Shartnoma tuzish uchun ijarachiga taklif yuboring: u havolani
                  ochib, telefon raqamini yuborishi bilan shu yerda chiqadi.
                </Notice>
                {user?.invite_link && (
                  <InviteLinkCard
                    inviteLink={user.invite_link}
                    title="Ijarachi taklif qilish"
                    description="Ijarachi havolani ochib, «Start» tugmasini bosadi va sizga bog'lanadi."
                  />
                )}
                <Button wide onClick={onReloadDrivers}>
                  Ro&apos;yxatni yangilash
                </Button>
              </>
            ) : (
              <div>
                <Select
                  aria-label="Ijarachi"
                  value={driverId}
                  onChange={(e) => setDriverChoice(e.target.value ? Number(e.target.value) : "")}
                >
                  <option value="">Ijarachini tanlang</option>
                  {approvedDrivers.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.full_name}, {showPhone(d.phone)}
                    </option>
                  ))}
                </Select>
                <p className="mt-1.5 text-[13px] leading-snug text-mute">
                  Kerakli ijarachi ro&apos;yxatda yo&apos;qmi? Unga «Sozlamalar»dagi taklif havolasini yuboring:
                  ochishi bilan shu yerda chiqadi.
                </p>
              </div>
            )}
          </Card>

          <Card className="space-y-3 p-4">
            <h2 className="font-semibold">To&apos;lov shartlari</h2>

            <TermsFields draft={terms} onChange={changeTerms} />
          </Card>

          <Card className="p-4">
            <TermsTotals draft={terms} />
          </Card>

          {/* Next to the button: at the top of the form it would be off screen */}
          {submitMessage && (
            <div ref={scrollToMessage}>
              <Notice tone="debt" reveal={false}>
                {submitMessage}
              </Notice>
            </div>
          )}

          <Button type="submit" look="main" size="l" wide state={checking ? "busy" : undefined}>
            Davom etish
          </Button>
        </form>
      </div>

      <Presence>
        {preview && (
          <ContractPreview
            carName={preview.payload.car_name ?? ""}
            plateNumber={preview.payload.plate_number ?? ""}
            renter={preview.renter}
            terms={preview.payload}
            totals={preview.totals}
            busy={busy}
            error={error}
            onConfirm={() => handleCreate(preview.payload)}
            onClose={() => {
              setPreview(null);
              setError(null);
            }}
          />
        )}
      </Presence>

      <Presence>
        {showLimitModal && (
          <LimitModal
            title={
              user?.is_frozen
                ? "Hisob muzlatilgan"
                : user?.is_subscription_active === false
                  ? "Obuna muddati tugagan"
                  : "Limit tugadi"
            }
            reason={limitModalReason || contractLimitReason}
            actionLabel={user?.is_frozen ? "Batafsil" : undefined}
            closeLabel="Orqaga qaytish"
            onClose={() => {
              setShowLimitModal(false);
              onNavigateCars();
            }}
          />
        )}
      </Presence>
    </>
  );
}
