"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { CarListItem, Driver, User as UserType, CreateContractPayload } from "@/types/fleet";
import { createContract } from "@/lib/api";
import { useAction } from "@/lib/useAction";
import { UzbekLicensePlateInput } from "@/components/UzbekLicensePlateInput";
import { InviteLinkCard } from "@/components/InviteLinkCard";
import { LimitModal } from "@/components/LimitModal";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Fact, Facts } from "@/components/ui/Facts";
import { DateInput, Field, Input, InputWithSign, Select, useField } from "@/components/ui/Field";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { Presence } from "@/components/ui/Presence";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import {
  formatUSD,
  formatPercent,
  getLocalDateString,
  getUzbekPlateInfo,
  showPhone,
  formatMoneyInput,
  parseMoneyValue,
} from "@/lib/utils";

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

const MONTH_CHOICES = [6, 12, 24, 36];

function MonthsSlider({ value, onChange }: { value: number; onChange: (months: number) => void }) {
  return (
    <input
      {...useField()}
      type="range"
      min="1"
      max="60"
      value={value}
      onChange={(e) => onChange(parseInt(e.target.value))}
      className="mt-2 block h-9 w-full cursor-pointer accent-brand"
    />
  );
}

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

  // Financials - blank by default as requested
  // Prefilled from a preselected car (previously done by a mount-time effect)
  const [carPrice, setCarPrice] = useState(() =>
    selectedCarForRent?.default_price && parseFloat(selectedCarForRent.default_price) > 0
      ? formatMoneyInput(selectedCarForRent.default_price)
      : ""
  );
  const [initialPayment, setInitialPayment] = useState("");
  const [annualPercent, setAnnualPercent] = useState(() =>
    formatPercent(user?.default_annual_percent) || "20"
  );
  const [monthsCount, setMonthsCount] = useState<number>(12);

  // Use local calendar date to avoid UTC shift showing yesterday's date
  const [startDate, setStartDate] = useState(() => getLocalDateString());
  const [paymentDay, setPaymentDay] = useState(() => String(new Date().getDate()));

  const { run, stateOf, error, setError } = useAction<"create">();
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
  const submitMessage = error ?? (renterMissing && !driverId ? renterMessage : null);

  const clearCar = () => {
    setCarId("");
    setCarName("");
    setPlateNumber("");
    setCarYear("");
    setCarNotes("");
    setCarPrice("");
  };

  const fillCar = (car: CarListItem) => {
    setCarId(car.id);
    setCarName(car.name);
    setPlateNumber(car.plate_number);
    setCarYear(car.year ? String(car.year) : "");
    setCarNotes(car.notes || "");
    setCarPrice(
      car.default_price && parseFloat(car.default_price) > 0
        ? formatMoneyInput(car.default_price)
        : ""
    );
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
      setAnnualPercent(formatPercent(userDefaultPercent));
    }
  }

  const handleSelectQuickCar = (car: CarListItem) => {
    // Tapping the selected car again clears the form to enter a new one
    if (carId === car.id) clearCar();
    else fillCar(car);
  };

  // Live Calculator computation
  const priceVal = parseMoneyValue(carPrice);
  const initialVal = parseMoneyValue(initialPayment);
  const percentVal = Math.round(parseFloat(annualPercent)) || 0;
  const monthsVal = monthsCount || 1;

  const principalVal = Math.max(0, priceVal - initialVal);
  const yearsVal = monthsVal / 12;
  const markupVal = principalVal * (percentVal / 100) * yearsVal;
  const totalVal = principalVal + markupVal;
  const monthlyVal = monthsVal > 0 ? totalVal / monthsVal : 0;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();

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

    if (!driverId) {
      setError(null);
      setRenterMissing(true);
      return;
    }

    if (!carPrice || priceVal <= 0) {
      setError("Mashina narxi kiritilishi shart (0 dan katta bo'lishi kerak).");
      return;
    }

    if (initialVal >= priceVal) {
      setError("Boshlang'ich to'lov mashina narxidan kam bo'lishi kerak.");
      return;
    }

    const percent = Number(annualPercent);
    if (!annualPercent || !Number.isInteger(percent) || percent < 0 || percent > 100) {
      setError("Yillik ustamani 0 dan 100 gacha butun son bilan kiriting.");
      return;
    }

    const payDay = Number(paymentDay);
    if (!Number.isInteger(payDay) || payDay < 1 || payDay > 31) {
      setError("To'lov kunini 1 dan 31 gacha kiriting.");
      return;
    }

    if (!startDate) {
      setError("Shartnoma boshlanish sanasini tanlang.");
      return;
    }

    const payload: CreateContractPayload = {
      ...(carId ? { car_id: Number(carId) } : {}),
      car_name: carName.trim(),
      plate_number: plateNumber.trim().toUpperCase(),
      car_year: carYear ? parseInt(carYear, 10) : null,
      car_notes: carNotes.trim(),
      driver_id: driverId,
      car_price: priceVal,
      initial_payment: initialVal,
      annual_percent: percentVal,
      months_count: monthsVal,
      payment_day: payDay,
      start_date: startDate,
    };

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
          setLimitModalReason(msg);
          setShowLimitModal(true);
        }
      },
    });
  };

  const handleStartDate = (val: string) => {
    setStartDate(val);
    const parts = val.split("-");
    if (parts.length === 3) {
      const parsedDay = parseInt(parts[2], 10);
      if (!isNaN(parsedDay) && parsedDay >= 1 && parsedDay <= 31) setPaymentDay(String(parsedDay));
    }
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

            <Field label="Mashina narxi">
              <InputWithSign
                before="$"
                type="text"
                inputMode="decimal"
                value={carPrice}
                onChange={(e) => setCarPrice(formatMoneyInput(e.target.value))}
                className="num"
              />
            </Field>

            <Field label="Boshlang'ich to'lov (ixtiyoriy)">
              <InputWithSign
                before="$"
                type="text"
                inputMode="decimal"
                value={initialPayment}
                onChange={(e) => setInitialPayment(formatMoneyInput(e.target.value))}
                className="num"
              />
            </Field>

            <div className="grid grid-cols-2 items-start gap-2">
              <Field label="Yillik ustama">
                <InputWithSign
                  after="%"
                  type="number"
                  inputMode="numeric"
                  value={annualPercent}
                  onChange={(e) => setAnnualPercent(e.target.value)}
                  className="num"
                />
              </Field>
              <Field label="To'lov kuni" hint="har oyning shu kuni">
                <Input
                  type="number"
                  inputMode="numeric"
                  value={paymentDay}
                  onChange={(e) => setPaymentDay(e.target.value)}
                  className="num"
                />
              </Field>
            </div>

            <Field label="Muddati">
              <p className="num mb-2 text-[25px] leading-none font-bold">{monthsCount} oy</p>
              <div role="group" aria-label="Tez tanlash" className="grid grid-cols-4 gap-2">
                {MONTH_CHOICES.map((m) => (
                  <Button
                    key={m}
                    size="s"
                    look={monthsCount === m ? "second" : "soft"}
                    aria-pressed={monthsCount === m}
                    onClick={() => setMonthsCount(m)}
                    className="num px-1!"
                  >
                    {m} oy
                  </Button>
                ))}
              </div>
              <MonthsSlider value={monthsCount} onChange={setMonthsCount} />
            </Field>

            <Field label="Boshlanish sanasi">
              <DateInput value={startDate} onChange={handleStartDate} />
            </Field>
          </Card>

          <Card className="p-4">
            <p className="text-sm text-mute">Har oylik to&apos;lov</p>
            <p className="num mt-0.5 text-[34px] leading-[1.15] font-bold tracking-[-.02em]">{formatUSD(monthlyVal)}</p>
            <p className="text-sm text-mute">{monthsVal} oy davomida</p>
            <Facts className="mt-3 border-t border-line pt-3">
              <Fact label="Qolgan qarz">{formatUSD(principalVal)}</Fact>
              <Fact label={`Yillik ustama (${percentVal}%)`}>+{formatUSD(markupVal)}</Fact>
              <Fact label="Jami to'lanadi" strong>
                {formatUSD(totalVal)}
              </Fact>
            </Facts>
          </Card>

          {/* Next to the button: at the top of the form it would be off screen */}
          {submitMessage && (
            <div ref={scrollToMessage}>
              <Notice tone="debt" reveal={false}>
                {submitMessage}
              </Notice>
            </div>
          )}

          <Button type="submit" look="main" size="l" wide state={stateOf("create")} doneLabel="Tuzildi">
            Shartnoma tuzish
          </Button>
        </form>
      </div>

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
