"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import {
  Calculator,
  CheckCircle2,
  AlertCircle,
  Plus,
  Zap,
} from "lucide-react";
import { CarListItem, Driver, User as UserType, CreateContractPayload } from "@/types/fleet";
import { createContract } from "@/lib/api";
import { UzbekLicensePlateInput } from "@/components/UzbekLicensePlateInput";
import { UzbekPhoneInput } from "@/components/UzbekPhoneInput";
import {
  formatUSD,
  formatPercent,
  getLocalDateString,
  getUzbekPlateInfo,
  validateUzbekPhone,
  cleanPhoneForBackend,
  formatMoneyInput,
  parseMoneyValue,
} from "@/lib/utils";

interface ContractTabProps {
  user: UserType | null;
  cars: CarListItem[];
  drivers: Driver[];
  selectedCarForRent?: CarListItem | null;
  onSuccess: (carId: number) => void;
  onNavigateCars: () => void;
}

export function ContractTab({
  user,
  cars,
  drivers,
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
  const contractLimitReason = `Free tarif limiti tugadi (maksimum ${maxContracts} ta shartnoma). Davom etish uchun Standart tarifga o'ting.`;
  const carLimitReason = `Tarif bo'yicha mashinalar limiti to'lgan (${user?.cars_count ?? 0} / ${user?.cars_limit ?? 0}). Davom etish uchun Standart tarifga o'ting.`;
  const isLimitHit =
    isContractLimitHit ||
    isCarLimitHit ||
    user?.is_frozen ||
    user?.is_subscription_active === false;

  const autoLimitReason = user?.is_frozen
    ? "Hisobingiz muzlatilgan. Iltimos, administrator bilan bog'laning yoki to'lovni amalga oshiring."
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

  // Driver State
  const [driverMode, setDriverMode] = useState<"new" | "existing">("new");
  const [driverId, setDriverId] = useState<number | "">(drivers[0]?.id || "");
  const [driverFullName, setDriverFullName] = useState("");
  const [driverPhone, setDriverPhone] = useState("+998 ");
  const [driverSecondaryPhone, setDriverSecondaryPhone] = useState("+998 ");
  const [showSecondaryPhone, setShowSecondaryPhone] = useState(false);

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
  const [paymentDay, setPaymentDay] = useState<number>(() => new Date().getDate());

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Sync form when selectedCarForRent changes (adjusted during render, not in an effect)
  const [prevCarForRent, setPrevCarForRent] = useState(selectedCarForRent);
  if (selectedCarForRent !== prevCarForRent) {
    setPrevCarForRent(selectedCarForRent);
    if (selectedCarForRent) {
      setCarId(selectedCarForRent.id);
      setCarName(selectedCarForRent.name);
      setPlateNumber(selectedCarForRent.plate_number);
      setCarYear(selectedCarForRent.year ? String(selectedCarForRent.year) : "");
      setCarNotes(selectedCarForRent.notes || "");
      if (selectedCarForRent.default_price && parseFloat(selectedCarForRent.default_price) > 0) {
        setCarPrice(formatMoneyInput(selectedCarForRent.default_price));
      }
    }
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
    if (carId === car.id) {
      // Toggle off / clear selection to allow entering a new car
      setCarId("");
      setCarName("");
      setPlateNumber("");
      setCarYear("");
      setCarNotes("");
    } else {
      setCarId(car.id);
      setCarName(car.name);
      setPlateNumber(car.plate_number);
      setCarYear(car.year ? String(car.year) : "");
      setCarNotes(car.notes || "");
      if (car.default_price && parseFloat(car.default_price) > 0) {
        setCarPrice(formatMoneyInput(car.default_price));
      }
    }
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

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (user?.is_frozen) {
      setLimitModalReason(
        "Hisobingiz muzlatilgan. Yangi shartnoma tuzish uchun avval obunani faollashtiring."
      );
      setShowLimitModal(true);
      return;
    }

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

    if (driverMode === "new") {
      if (!driverFullName.trim()) {
        setError("Iltimos, yangi haydovchining ism-familiyasini kiriting.");
        return;
      }
      const primaryInfo = validateUzbekPhone(driverPhone);
      if (primaryInfo.hasOperator && !primaryInfo.isValidOperator) {
        setError("Haydovchi telefon raqamida noto'g'ri operator kodi kiritildi.");
        return;
      }
      if (!primaryInfo.isValid) {
        setError("Haydovchi telefon raqami to'liq kiritilishi shart (+998 (XX) XXX-XX-XX).");
        return;
      }

      if (showSecondaryPhone && driverSecondaryPhone.trim() && driverSecondaryPhone.trim() !== "+998") {
        const secInfo = validateUzbekPhone(driverSecondaryPhone);
        if (secInfo.hasOperator && !secInfo.isValidOperator) {
          setError("Qo'shimcha telefon raqamida noto'g'ri operator kodi kiritildi.");
          return;
        }
        if (!secInfo.isValid) {
          setError("Qo'shimcha telefon raqami to'liq kiritilishi shart (+998 (XX) XXX-XX-XX) yoki o'chirib tashlang.");
          return;
        }
      }
    } else {
      if (!driverId) {
        setError("Iltimos, mavjud haydovchilardan birini tanlang.");
        return;
      }
    }

    if (!carPrice || priceVal <= 0) {
      setError("Mashina narxi kiritilishi shart (0 dan katta bo'lishi kerak).");
      return;
    }

    if (initialVal >= priceVal) {
      setError("Boshlang'ich to'lov mashina narxidan kam bo'lishi kerak.");
      return;
    }

    try {
      setLoading(true);
      setError(null);

      const payload: CreateContractPayload = {
        ...(carId ? { car_id: Number(carId) } : {}),
        car_name: carName.trim(),
        plate_number: plateNumber.trim().toUpperCase(),
        car_year: carYear ? parseInt(carYear, 10) : null,
        car_notes: carNotes.trim(),
        ...(driverMode === "new"
          ? {
              driver_full_name: driverFullName.trim(),
              driver_phone: cleanPhoneForBackend(driverPhone),
              driver_secondary_phone:
                showSecondaryPhone && validateUzbekPhone(driverSecondaryPhone).isValid
                  ? cleanPhoneForBackend(driverSecondaryPhone)
                  : "",
            }
          : {
              driver_id: Number(driverId),
            }),
        car_price: priceVal,
        initial_payment: initialVal,
        annual_percent: percentVal,
        months_count: monthsVal,
        payment_day: paymentDay,
        start_date: startDate,
      };

      const contract = await createContract(payload);
      onSuccess(contract.car || (carId ? Number(carId) : 0));
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Shartnoma tuzishda xatolik yuz berdi.";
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
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-3">
      {/* Title */}
      <div>
        <h1 className="text-xl font-bold text-slate-900 leading-tight">
          Yangi Shartnoma
        </h1>
        <p className="text-xs text-slate-500">
          Mashina, haydovchi va to&apos;lov grafigi
        </p>
      </div>

      {/* Urgent Frozen / Expired / Limit Block Banner */}
      {user && isLimitHit && (
        <div className="p-4 rounded-2xl bg-rose-50 border border-rose-200 space-y-2.5">
          <div className="flex items-start gap-2.5 text-rose-800">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-600" />
            <div className="text-xs leading-relaxed">
              <p className="font-bold">
                {user.is_frozen
                  ? "❄️ Hisobingiz muzlatilgan"
                  : user.is_subscription_active === false
                  ? "⚠️ Obuna muddati tugagan"
                  : isContractLimitHit
                  ? `⚠️ Free tarif limiti tugagan (${activeContractsCount} / ${maxContracts})`
                  : `⚠️ Mashinalar limiti to'lgan (${user.cars_count} / ${user.cars_limit})`}
              </p>
              <p className="text-rose-700 mt-0.5">
                Yangi shartnoma qo&apos;shish uchun Standart tarifga o&apos;ting va Paynet orqali to&apos;lov qiling.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => router.push("/subscription")}
            className="w-full py-2.5 px-4 bg-rose-600 hover:bg-rose-700 text-white font-bold text-xs rounded-xl transition flex items-center justify-center gap-1.5 cursor-pointer"
          >
            <Zap className="w-3.5 h-3.5 text-amber-300" />
            <span>Standart tarifga o&apos;tish (/subscription)</span>
          </button>
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-3">
        {error && (
          <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-xs rounded-xl flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* 1. Inline Car Details & Optional Quick Select */}
        <div className="bg-white p-4 rounded-2xl border border-slate-100 shadow-xs space-y-3">
          <div className="flex items-center justify-between">
            <label className="block text-xs font-bold text-slate-800 uppercase tracking-wide">
              1. Avtomobil ma&apos;lumotlari *
            </label>
            {carId ? (
              <button
                type="button"
                onClick={() => {
                  setCarId("");
                  setCarName("");
                  setPlateNumber("");
                }}
                className="text-[12px] font-semibold text-blue-600 hover:text-blue-700"
              >
                Yangi mashina kiritish
              </button>
            ) : null}
          </div>

          {/* Quick-select chips if available cars exist in the fleet */}
          {availableCars.length > 0 && (
            <div className="space-y-1.5 pb-1">
              <span className="text-[12px] text-slate-500 font-medium block">
                Parkdagi bo&apos;sh mashinalar (tezkor tanlash):
              </span>
              <div className="flex flex-wrap gap-1.5">
                {availableCars.map((car) => {
                  const isSelected = carId === car.id;
                  return (
                    <button
                      key={car.id}
                      type="button"
                      onClick={() => handleSelectQuickCar(car)}
                      className={`text-xs px-2.5 py-1 rounded-lg border font-medium transition ${
                        isSelected
                          ? "bg-blue-600 text-white border-blue-600 shadow-xs"
                          : "bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100"
                      }`}
                    >
                      🚗 {car.name} ({car.plate_number})
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <div>
              <label className="block text-[12px] font-medium text-slate-600 mb-1">
                Mashina modeli / nomi *
              </label>
              <input
                type="text"
                required
                value={carName}
                onChange={(e) => {
                  setCarName(e.target.value);
                  if (carId) setCarId("");
                }}
                placeholder="Chevrolet Cobalt"
                className="w-full px-3.5 py-2.5 text-sm bg-white border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 font-medium"
              />
            </div>

            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="block text-[12px] font-medium text-slate-600">
                  Davlat raqami *
                </label>
              </div>
              <UzbekLicensePlateInput
                value={plateNumber}
                onChange={(formatted) => {
                  setPlateNumber(formatted);
                  if (carId) setCarId("");
                }}
              />
            </div>
          </div>

          <div className="grid grid-cols-[7.5rem_1fr] gap-2.5">
            <div>
              <label className="block text-[12px] font-medium text-slate-600 mb-1">
                Yili (ixtiyoriy)
              </label>
              <input
                type="number"
                min="1990"
                max="2099"
                value={carYear}
                onChange={(e) => {
                  setCarYear(e.target.value);
                  if (carId) setCarId("");
                }}
                placeholder="2023"
                className="w-full px-3.5 py-2.5 text-sm bg-white border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 font-medium"
              />
            </div>

            <div>
              <label className="block text-[12px] font-medium text-slate-600 mb-1">
                Izoh (ixtiyoriy)
              </label>
              <input
                type="text"
                value={carNotes}
                onChange={(e) => {
                  setCarNotes(e.target.value);
                  if (carId) setCarId("");
                }}
                placeholder="Oq rang, gaz"
                className="w-full px-3.5 py-2.5 text-sm bg-white border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500"
              />
            </div>
          </div>
        </div>

        {/* 2. Driver Selection / Inline Creation */}
        <div className="bg-white p-4 rounded-2xl border border-slate-100 shadow-xs space-y-3">
          <div className="flex items-center justify-between">
            <label className="block text-xs font-bold text-slate-800 uppercase tracking-wide">
              2. Haydovchi *
            </label>
            <div className="flex bg-slate-100 p-0.5 rounded-lg text-xs font-medium">
              <button
                type="button"
                onClick={() => setDriverMode("new")}
                className={`px-2.5 py-1 rounded-md transition ${
                  driverMode === "new" ? "bg-white text-blue-700 font-semibold shadow-xs" : "text-slate-600"
                }`}
              >
                Yangi
              </button>
              <button
                type="button"
                onClick={() => setDriverMode("existing")}
                className={`px-2.5 py-1 rounded-md transition ${
                  driverMode === "existing" ? "bg-white text-blue-700 font-semibold shadow-xs" : "text-slate-600"
                }`}
              >
                Mavjud ({drivers.length})
              </button>
            </div>
          </div>

          {driverMode === "new" ? (
            <div className="grid grid-cols-1 gap-2.5">
              <div>
                <label className="block text-[12px] font-medium text-slate-600 mb-1">
                  Haydovchi F.I.SH *
                </label>
                <input
                  type="text"
                  required
                  value={driverFullName}
                  onChange={(e) => setDriverFullName(e.target.value)}
                  placeholder="Ali Valiyev"
                  className="w-full px-3.5 py-2.5 text-sm bg-white border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500"
                />
              </div>
              <div className="space-y-2.5">
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="block text-[12px] font-medium text-slate-600">
                      Asosiy telefon raqami *
                    </label>
                  </div>
                  <UzbekPhoneInput
                    value={driverPhone}
                    onChange={(formatted) => setDriverPhone(formatted)}
                    placeholder="+998 (90) 123-45-67"
                    required
                  />
                </div>

                {!showSecondaryPhone ? (
                  <div>
                    <button
                      type="button"
                      onClick={() => {
                        setShowSecondaryPhone(true);
                        setDriverSecondaryPhone("+998 ");
                      }}
                      className="inline-flex items-center gap-1.5 text-xs font-semibold text-blue-600 hover:text-blue-700 hover:bg-blue-50 py-1.5 px-3 rounded-xl border border-dashed border-blue-200 transition"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      Qo&apos;shimcha telefon raqami qo&apos;shish
                    </button>
                  </div>
                ) : (
                  <div className="p-3 bg-slate-50 border border-slate-200/80 rounded-2xl space-y-1.5 animate-in fade-in duration-150">
                    <div className="flex items-center justify-between">
                      <label className="block text-[12px] font-medium text-slate-700">
                        Qo&apos;shimcha telefon raqami (ixtiyoriy)
                      </label>
                      <button
                        type="button"
                        onClick={() => {
                          setShowSecondaryPhone(false);
                          setDriverSecondaryPhone("+998 ");
                        }}
                        className="text-xs text-rose-600 hover:text-rose-700 font-semibold hover:underline"
                      >
                        ✕ Bekor qilish
                      </button>
                    </div>
                    <UzbekPhoneInput
                      value={driverSecondaryPhone}
                      onChange={(formatted) => setDriverSecondaryPhone(formatted)}
                      placeholder="+998 (93) 987-65-43"
                    />
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div>
              {drivers.length === 0 ? (
                <p className="text-xs text-slate-500 italic p-2 bg-slate-50 rounded-lg">
                  Avvalroq kiritilgan haydovchilar mavjud emas. Yangi haydovchi kiriting.
                </p>
              ) : (
                <select
                  value={driverId}
                  onChange={(e) => setDriverId(Number(e.target.value))}
                  className="w-full px-3.5 py-2.5 text-sm font-medium bg-white border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500"
                >
                  {drivers.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.full_name} ({d.phone}{d.secondary_phone ? `, ${d.secondary_phone}` : ""})
                    </option>
                  ))}
                </select>
              )}
            </div>
          )}
        </div>

        {/* 3. Financial Inputs (USD) */}
        <div className="bg-white p-4 rounded-2xl border border-slate-100 shadow-xs space-y-3">
          <label className="block text-xs font-bold text-slate-800 uppercase tracking-wide">
            3. Moliyaviy Shartlar ($ USD)
          </label>

          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label className="block text-[12px] font-medium text-slate-600 mb-1">
                Mashina narxi ($) *
              </label>
              <div className="relative">
                <span className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 font-bold">$</span>
                <input
                  type="text"
                  inputMode="decimal"
                  required
                  value={carPrice}
                  onChange={(e) => setCarPrice(formatMoneyInput(e.target.value))}
                  className="w-full pl-7 pr-3 py-2 text-sm font-semibold bg-white border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500"
                />
              </div>
            </div>

            <div>
              <label className="block text-[12px] font-medium text-slate-600 mb-1">
                Boshlang&apos;ich to&apos;lov ($)
              </label>
              <div className="relative">
                <span className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 font-bold">$</span>
                <input
                  type="text"
                  inputMode="decimal"
                  value={initialPayment}
                  onChange={(e) => setInitialPayment(formatMoneyInput(e.target.value))}
                  className="w-full pl-7 pr-3 py-2 text-sm font-semibold bg-white border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500"
                />
              </div>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label className="block text-[12px] font-medium text-slate-600 mb-1">
                Yillik ustama foiz (%) *
              </label>
              <div className="relative">
                <input
                  type="number"
                  step="1"
                  min="0"
                  max="100"
                  required
                  value={annualPercent}
                  onChange={(e) => setAnnualPercent(e.target.value)}
                  className="w-full px-3 pr-8 py-2 text-sm font-semibold bg-white border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                />
                <span className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 font-bold pointer-events-none select-none">%</span>
              </div>
            </div>

            <div>
              <label className="block text-[12px] font-medium text-slate-600 mb-1">
                Oylik to&apos;lov kuni (1-31) *
              </label>
              <input
                type="number"
                min="1"
                max="31"
                required
                value={paymentDay}
                onChange={(e) => setPaymentDay(parseInt(e.target.value) || 1)}
                className="w-full px-3 py-2 text-sm font-semibold bg-white border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500"
              />
            </div>
          </div>

          {/* Months Count & Quick Presets */}
          <div>
            <div className="flex justify-between items-center mb-1.5">
              <label className="block text-[12px] font-medium text-slate-600">
                Muddat (oylarda): <span className="font-bold text-slate-900">{monthsCount} oy</span>
              </label>
            </div>

            <div className="grid grid-cols-4 gap-1.5 mb-2">
              {[6, 12, 24, 36].map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setMonthsCount(m)}
                  className={`py-1.5 px-2 text-xs font-semibold rounded-lg border transition ${
                    monthsCount === m
                      ? "bg-blue-600 text-white border-blue-600 shadow-xs"
                      : "bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100"
                  }`}
                >
                  {m} oy
                </button>
              ))}
            </div>

            <input
              type="range"
              min="1"
              max="60"
              value={monthsCount}
              onChange={(e) => setMonthsCount(parseInt(e.target.value))}
              className="w-full accent-blue-600 cursor-pointer"
            />
          </div>

          {/* Start Date */}
          <div>
            <label className="block text-[12px] font-medium text-slate-600 mb-1">
              Shartnoma boshlanish sanasi *
            </label>
            <input
              type="date"
              required
              value={startDate}
              onChange={(e) => {
                const val = e.target.value;
                setStartDate(val);
                if (val) {
                  const parts = val.split("-");
                  if (parts.length === 3) {
                    const parsedDay = parseInt(parts[2], 10);
                    if (!isNaN(parsedDay) && parsedDay >= 1 && parsedDay <= 31) {
                      setPaymentDay(parsedDay);
                    }
                  }
                }
              }}
              className="w-full px-3.5 py-2 text-sm bg-white border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 font-medium"
            />
          </div>
        </div>

        {/* 4. Live Calculator Preview Card */}
        <div className="bg-gradient-to-br from-slate-900 to-indigo-950 text-white p-5 rounded-3xl shadow-md space-y-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-blue-300 uppercase tracking-wider">
            <Calculator className="w-4 h-4" />
            Jonli Hisob-kitob Natijasi
          </div>

          <div className="grid grid-cols-2 gap-2 text-xs text-slate-300">
            <div>
              <p className="text-[12px] text-slate-400">Qoldiq qarz (Asosiy):</p>
              <p className="font-semibold text-white">{formatUSD(principalVal)}</p>
            </div>
            <div>
              <p className="text-[12px] text-slate-400">Yillik ustama ({percentVal}%):</p>
              <p className="font-semibold text-emerald-400">+{formatUSD(markupVal)}</p>
            </div>
            <div className="col-span-2 pt-1 border-t border-white/10">
              <p className="text-[12px] text-slate-400">Jami to&apos;lanadigan summa:</p>
              <p className="font-bold text-white text-sm">{formatUSD(totalVal)}</p>
            </div>
          </div>

          {/* Prominent Monthly Amount */}
          <div className="p-3 bg-white/10 rounded-2xl flex items-center justify-between border border-white/10">
            <div>
              <p className="text-[12px] text-blue-200 uppercase font-medium">Har oylik to&apos;lov</p>
              <p className="text-xl font-black text-white">{formatUSD(monthlyVal)}</p>
            </div>
            <span className="text-xs font-semibold text-blue-200 bg-white/10 px-2.5 py-1 rounded-full">
              {monthsVal} oy davomida
            </span>
          </div>
        </div>

        {/* Submit Button */}
        <button
          type="submit"
          disabled={loading}
          className="w-full flex items-center justify-center gap-2 py-3 px-4 bg-blue-600 hover:bg-blue-700 text-white font-bold text-sm rounded-2xl shadow-sm transition disabled:opacity-50 cursor-pointer"
        >
          <CheckCircle2 className="w-5 h-5" />
          {loading ? "Shartnoma tuzilmoqda..." : "Shartnomani tasdiqlash va tuzish"}
        </button>
      </form>

      {/* Subscription Limit Modal */}
      {showLimitModal && (
        <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 animate-in fade-in duration-200">
          <div className="bg-white rounded-3xl p-5 max-w-sm w-full space-y-4 shadow-2xl text-center animate-in zoom-in-95 duration-200">
            <div className="w-14 h-14 mx-auto rounded-2xl bg-amber-50 text-amber-600 flex items-center justify-center border border-amber-200/70 shadow-xs">
              <Zap className="w-7 h-7" />
            </div>
            <div className="space-y-1.5">
              <h3 className="font-bold text-base text-slate-900">
                Tarif Limiti Yetib Keldi
              </h3>
              <p className="text-xs text-slate-600 leading-relaxed">
                {limitModalReason || contractLimitReason}
              </p>
            </div>

            <div className="space-y-2 pt-2">
              <button
                type="button"
                onClick={() => router.push("/subscription")}
                className="w-full py-3 px-4 bg-blue-600 hover:bg-blue-700 active:scale-[0.99] text-white font-bold text-xs rounded-xl shadow-xs transition flex items-center justify-center gap-2 cursor-pointer"
              >
                <Zap className="w-4 h-4 text-amber-300" />
                <span>Standart tarifga o&apos;tish</span>
              </button>
              <button
                data-dialog-close
                type="button"
                onClick={() => {
                  setShowLimitModal(false);
                  onNavigateCars();
                }}
                className="w-full py-2.5 px-4 bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold text-xs rounded-xl transition cursor-pointer"
              >
                Orqaga qaytish
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
