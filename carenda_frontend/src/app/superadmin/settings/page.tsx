"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { ImagePlus, QrCode } from "lucide-react";
import { getSuperadminSettings, updateSuperadminSettings } from "@/lib/api";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { formatSum } from "@/lib/utils";
import { SubscriptionSettings } from "@/types/subscription";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Field, Input, InputWithSign } from "@/components/ui/Field";
import { LoadError } from "@/components/ui/LoadError";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { Loading, Skeleton } from "@/components/ui/Skeleton";

type TextField =
  | "standart_price"
  | "free_duration_days"
  | "free_max_contracts"
  | "card_number"
  | "card_holder"
  | "paynet_url"
  | "support_telegram";
type Values = Record<TextField, string>;
type Errors = Partial<Record<TextField | "paynet_qr_image", string>>;

const QR_TYPES = ["image/png", "image/jpeg", "image/webp"];
const QR_MAX_BYTES = 2 * 1024 * 1024;
const CARD_DIGITS = 16;

const digitsOf = (value: string) => value.replace(/\D/g, "");

const toValues = (settings: SubscriptionSettings): Values => ({
  standart_price: String(settings.standart_price ?? settings.standard_plan_price),
  free_duration_days: String(settings.free_duration_days ?? ""),
  free_max_contracts: String(settings.free_max_contracts ?? ""),
  card_number: settings.card_number || "",
  card_holder: settings.card_holder || "",
  paynet_url: settings.paynet_url || "",
  support_telegram: settings.support_telegram || "",
});

/** What goes to the server: the card in groups of four, the username without an address around it. */
function clean(values: Values): Values {
  const username = values.support_telegram.trim().replace(/^(https?:\/\/)?(t\.me\/)?@?/i, "");
  return {
    ...values,
    card_number: digitsOf(values.card_number).replace(/(\d{4})(?=\d)/g, "$1 "),
    card_holder: values.card_holder.trim(),
    paynet_url: values.paynet_url.trim(),
    support_telegram: username && `@${username}`,
  };
}

function findErrors(values: Values): Errors {
  const errors: Errors = {};
  if (!values.standart_price) errors.standart_price = "Tarif narxini kiriting.";
  if (!(Number(values.free_duration_days) >= 1)) errors.free_duration_days = "Kamida 1 kun kiriting.";
  if (!(Number(values.free_max_contracts) >= 1)) errors.free_max_contracts = "Kamida 1 ta kiriting.";
  if (values.card_number && digitsOf(values.card_number).length !== CARD_DIGITS)
    errors.card_number = `Karta raqami ${CARD_DIGITS} ta raqamdan iborat bo'ladi. Tekshirib qayta yozing.`;
  if (values.paynet_url && !/^https?:\/\/\S+\.\S+$/i.test(values.paynet_url))
    errors.paynet_url = "Havola https:// bilan boshlanishi kerak.";
  if (values.support_telegram && !/^@\w{4,32}$/.test(values.support_telegram))
    errors.support_telegram = "Telegram nomini @username ko'rinishida yozing.";
  return errors;
}

function SettingsForm({ saved, onSaved }: { saved: SubscriptionSettings; onSaved: (settings: SubscriptionSettings) => void }) {
  const [values, setValues] = useState<Values>(() => toValues(saved));
  const [errors, setErrors] = useState<Errors>({});
  const [qr, setQr] = useState<{ file: File; url: string } | null>(null);
  const { run, stateOf, busy, error, setError } = useAction<"save">();
  const form = useRef<HTMLFormElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  // The browser keeps the chosen picture in memory until its address is given back
  useEffect(() => () => URL.revokeObjectURL(qr?.url ?? ""), [qr]);

  const change = (field: TextField, value: string) => {
    setValues((current) => ({ ...current, [field]: value }));
    setErrors((current) => ({ ...current, [field]: undefined }));
    setError(null);
  };

  const handleFile = (file: File | undefined) => {
    if (!file) return;
    const problem = !QR_TYPES.includes(file.type)
      ? "Faqat PNG, JPG yoki WEBP rasm yuklash mumkin."
      : file.size > QR_MAX_BYTES
        ? "Rasm hajmi 2 MB dan oshmasligi kerak."
        : undefined;
    setErrors((current) => ({ ...current, paynet_qr_image: problem }));
    if (!problem) setQr({ file, url: URL.createObjectURL(file) });
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = clean(values);
    const found = findErrors(cleaned);
    setErrors(found);
    if (Object.keys(found).length > 0) {
      // Once they are on the screen: the first field that is wrong
      requestAnimationFrame(() => form.current?.querySelector<HTMLElement>("[aria-invalid=true]")?.focus());
      return;
    }
    const payload = new FormData();
    Object.entries(cleaned).forEach(([field, value]) => payload.append(field, value));
    if (qr) payload.append("paynet_qr_image", qr.file);
    void run("save", {
      request: () => updateSuperadminSettings(payload),
      onDone: (settings) => {
        setValues(toValues(settings));
        setQr(null);
        onSaved(settings);
        notify("Sozlamalar saqlandi", "success");
      },
      fallback: "Saqlab bo'lmadi. Qayta urinib ko'ring.",
    });
  };

  const qrImage = qr?.url ?? saved.paynet_qr_image;
  const cannotBePaid = !saved.card_number && !saved.paynet_url && !saved.paynet_qr_image;

  return (
    <form ref={form} noValidate onSubmit={handleSubmit} inert={busy} className="space-y-3">
      {cannotBePaid && (
        <Notice tone="warn" title="To'lov ma'lumotlari kiritilmagan">
          Arendator Standart tarif uchun qayerga to&apos;lashni ko&apos;rmayapti. Karta raqami, Paynet havolasi yoki QR
          koddan kamida bittasini kiriting.
        </Notice>
      )}

      <Card className="space-y-4 p-4">
        <h2 className="font-semibold">Tariflar</h2>
        <Field
          label="Standart tarif narxi"
          error={errors.standart_price}
          hint={values.standart_price && `Arendator oyiga ${formatSum(values.standart_price)} so'm to'laydi.`}
        >
          <InputWithSign
            after="so'm"
            inputMode="numeric"
            maxLength={9}
            value={values.standart_price}
            onChange={(e) => change("standart_price", digitsOf(e.target.value))}
            className="num pr-16"
          />
        </Field>
        <div className="grid grid-cols-2 items-start gap-2">
          <Field label="Free muddati" error={errors.free_duration_days} hint="Yangi arendator uchun">
            <InputWithSign
              after="kun"
              inputMode="numeric"
              maxLength={3}
              value={values.free_duration_days}
              onChange={(e) => change("free_duration_days", digitsOf(e.target.value))}
              className="num pr-14"
            />
          </Field>
          <Field label="Free limiti" error={errors.free_max_contracts} hint="Mashina va faol shartnoma soni">
            <InputWithSign
              after="ta"
              inputMode="numeric"
              maxLength={3}
              value={values.free_max_contracts}
              onChange={(e) => change("free_max_contracts", digitsOf(e.target.value))}
              className="num"
            />
          </Field>
        </div>
      </Card>

      <Card className="space-y-4 p-4">
        <div>
          <h2 className="font-semibold">To&apos;lov ma&apos;lumotlari</h2>
          <p className="mt-0.5 text-sm leading-snug text-mute">Arendator Standart tarif uchun shu yerga to&apos;laydi.</p>
        </div>
        <Field label="Karta raqami" error={errors.card_number}>
          <Input
            inputMode="numeric"
            autoComplete="off"
            maxLength={23}
            value={values.card_number}
            onChange={(e) => change("card_number", e.target.value)}
            placeholder="0000 0000 0000 0000"
            className="num"
          />
        </Field>
        <Field label="Karta egasi">
          <Input
            autoComplete="off"
            maxLength={100}
            value={values.card_holder}
            onChange={(e) => change("card_holder", e.target.value)}
            placeholder="Ism va familiya"
          />
        </Field>
        <Field label="Paynet havolasi" error={errors.paynet_url}>
          <Input
            type="url"
            inputMode="url"
            autoComplete="off"
            maxLength={500}
            value={values.paynet_url}
            onChange={(e) => change("paynet_url", e.target.value)}
            placeholder="https://"
          />
        </Field>

        <div>
          <p className="mb-1.5 text-sm leading-5 font-semibold">QR kod rasmi</p>
          <div className="flex items-center gap-3">
            <span className="grid size-20 shrink-0 place-items-center overflow-hidden rounded-control bg-soft text-mute">
              {qrImage ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={qrImage} alt="QR kod" className="size-full bg-white object-contain p-1" />
              ) : (
                <QrCode className="size-8" aria-hidden="true" />
              )}
            </span>
            <div className="min-w-0">
              <Button icon={ImagePlus} onClick={() => fileInput.current?.click()}>
                {qrImage ? "Almashtirish" : "Rasm tanlash"}
              </Button>
              <p className={`mt-1.5 text-[13px] leading-snug ${errors.paynet_qr_image ? "font-semibold text-debt-ink" : "text-mute"}`}>
                {errors.paynet_qr_image ?? (qr ? "Yangi rasm «Saqlash» bosilgach qo'yiladi." : "PNG, JPG yoki WEBP, 2 MB gacha.")}
              </p>
            </div>
            <input
              ref={fileInput}
              type="file"
              accept={QR_TYPES.join(",")}
              aria-label="QR kod rasmi"
              className="hidden"
              onChange={(e) => {
                handleFile(e.target.files?.[0]);
                // The same picture can be chosen again
                e.target.value = "";
              }}
            />
          </div>
        </div>
      </Card>

      <Card className="p-4">
        <Field
          label="Yordam uchun Telegram"
          error={errors.support_telegram}
          hint="Arendator savol bo'lsa, shu yerga yozadi."
        >
          <Input
            autoComplete="off"
            autoCapitalize="none"
            maxLength={60}
            value={values.support_telegram}
            onChange={(e) => change("support_telegram", e.target.value)}
            placeholder="@username"
          />
        </Field>
      </Card>

      {error && <Notice tone="debt">{error}</Notice>}

      <Button type="submit" look="main" size="l" wide state={stateOf("save")} doneLabel="Saqlandi">
        Saqlash
      </Button>
    </form>
  );
}

export default function SuperadminSettingsPage() {
  const [settings, setSettings] = useState<SubscriptionSettings | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [retrying, setRetrying] = useState(false);

  // Promise chain (not async/await) so every setState runs in a callback.
  const load = useCallback(
    () =>
      void getSuperadminSettings()
        .then((loaded) => {
          // A form filled from an empty answer would erase the saved card and links.
          if ((loaded?.standart_price ?? loaded?.standard_plan_price) == null)
            throw new Error("Server sozlamalarni qaytarmadi.");
          setSettings(loaded);
          setLoadError(null);
        })
        .catch(setLoadError)
        .finally(() => setRetrying(false)),
    []
  );
  useEffect(load, [load]);

  return (
    <div className="mx-auto max-w-xl">
      <PageHeader title="Tarif va to'lov" subtitle="Narx, Free sharti va to'lov ma'lumotlari" />
      {/* No form without loaded values: saving it would overwrite the real ones. */}
      {settings ? (
        <SettingsForm saved={settings} onSaved={setSettings} />
      ) : loadError !== null ? (
        <LoadError
          error={loadError}
          busy={retrying}
          onRetry={() => {
            setRetrying(true);
            load();
          }}
        />
      ) : (
        <Loading>
          <Skeleton className="h-60" />
          <Skeleton className="h-96" />
        </Loading>
      )}
    </div>
  );
}
