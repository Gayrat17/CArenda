"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Check, Copy } from "lucide-react";
import {
  MerchantAccount,
  PaymentProvider,
  PROVIDER_LABELS,
  getMerchantAccounts,
  saveMerchantAccount,
} from "@/lib/payments";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { useCopy } from "@/lib/useCopy";
import { Badge } from "@/components/ui/Badge";
import { Button, IconButton } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Field, Input } from "@/components/ui/Field";
import { Notice } from "@/components/ui/Notice";
import { Loading, Skeleton } from "@/components/ui/Skeleton";
import { Switch } from "@/components/ui/Switch";
import { Tabs } from "@/components/ui/Tabs";

interface FormState {
  merchant_id: string;
  service_id: string;
  secret_key: string;
  test_mode: boolean;
  is_active: boolean;
}

const EMPTY: FormState = {
  merchant_id: "",
  service_id: "",
  secret_key: "",
  test_mode: false,
  is_active: true,
};

function toForm(acc?: MerchantAccount): FormState {
  if (!acc) return EMPTY;
  return {
    merchant_id: acc.merchant_id,
    service_id: acc.service_id,
    secret_key: "",
    test_mode: acc.test_mode,
    is_active: acc.is_active,
  };
}

/** What each provider calls the value: the owner looks for these words in its cabinet. */
const FIELDS: Record<PaymentProvider, { id: [string, string]; key: [string, string] }> = {
  click: {
    id: ["Merchant raqami", "Click Merchant kabinetida «Merchant ID» deb yozilgan"],
    key: ["Maxfiy kalit", "Kabinetda «Secret key» deb yozilgan"],
  },
  payme: {
    id: ["Kassa raqami", "Payme Business kabinetida «ID kassa (Merchant ID)» deb yozilgan"],
    key: ["Kassa kaliti (parol)", "Kabinetda «Ключ» deb yozilgan"],
  },
};

const ADDRESSES = [
  ["prepare_url", "Tayyorlash manzili", "Prepare URL"],
  ["complete_url", "Yakunlash manzili", "Complete URL"],
  ["endpoint_url", "Ulanish manzili", "Endpoint URL"],
] as const;

function AddressRow({ name, original, value }: { name: string; original: string; value: string }) {
  const { copied, copy } = useCopy();
  return (
    <div>
      <p className="text-sm leading-5 font-semibold">{name}</p>
      <p className="text-[13px] text-mute">Kabinetda: «{original}»</p>
      <div className="mt-1.5 flex items-center gap-2">
        <p className="min-w-0 flex-1 rounded-control bg-soft px-3.5 py-2.5 text-sm break-all select-all">{value}</p>
        <IconButton
          icon={copied ? Check : Copy}
          label={copied ? "Nusxalandi" : `Nusxalash: ${name}`}
          onClick={() => copy(value)}
          className={copied ? "text-paid!" : undefined}
        />
      </div>
    </div>
  );
}

/** Arendator's own Click / Payme cashbox: renters' monthly payments go straight to it. */
export function MerchantSettingsCard() {
  const [accounts, setAccounts] = useState<MerchantAccount[]>([]);
  const [provider, setProvider] = useState<PaymentProvider>("click");
  const [form, setForm] = useState<FormState>(EMPTY);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const { run, stateOf, busy, error, setError } = useAction<PaymentProvider>();

  const load = useCallback(
    () =>
      getMerchantAccounts()
        .then((list) => {
          setAccounts(list);
          setForm(toForm(list.find((a) => a.provider === "click")));
          setLoadFailed(false);
        })
        .catch(() => setLoadFailed(true))
        .finally(() => {
          setLoading(false);
          setRetrying(false);
        }),
    []
  );

  useEffect(() => {
    void load();
  }, [load]);

  const current = accounts.find((a) => a.provider === provider);
  const [idText, keyText] = [FIELDS[provider].id, FIELDS[provider].key];

  const switchProvider = (p: PaymentProvider) => {
    setProvider(p);
    setForm(toForm(accounts.find((a) => a.provider === p)));
    setError(null);
  };

  const handleSave = () => {
    const payload = {
      provider,
      merchant_id: form.merchant_id,
      service_id: provider === "click" ? form.service_id : "",
      test_mode: form.test_mode,
      is_active: form.is_active,
      ...(form.secret_key ? { secret_key: form.secret_key } : {}),
    };
    void run(provider, {
      request: () =>
        saveMerchantAccount(payload).then((acc) => {
          setAccounts((prev) => [...prev.filter((a) => a.provider !== acc.provider), acc]);
          setForm(toForm(acc));
          return acc;
        }),
      onDone: () => notify("Saqlandi", "success", `${PROVIDER_LABELS[payload.provider]} sozlamalari`),
      fallback: "Saqlashda xatolik.",
    });
  };

  return (
    <Card className="space-y-4 p-4">
      <div>
        <h2 className="font-semibold">Onlayn to&apos;lov qabul qilish</h2>
        <p className="mt-0.5 text-sm leading-snug text-mute">
          Ijarachi oylik to&apos;lovni Click yoki Payme orqali to&apos;laydi. Pul to&apos;g&apos;ridan-to&apos;g&apos;ri
          sizning kassangizga tushadi va to&apos;lov o&apos;zi belgilanadi.
        </p>
      </div>

      {loading ? (
        <Loading>
          <Skeleton className="h-11" small />
          <Skeleton className="h-[72px]" small />
          <Skeleton className="h-[72px]" small />
        </Loading>
      ) : loadFailed ? (
        <Notice
          tone="debt"
          reveal={false}
          action={
            <Button
              size="s"
              look="main"
              state={retrying ? "busy" : undefined}
              onClick={() => {
                setRetrying(true);
                void load();
              }}
            >
              Qayta urinish
            </Button>
          }
        >
          To&apos;lov sozlamalarini yuklab bo&apos;lmadi.
        </Notice>
      ) : (
        // The answer to "save" fills the form again, so the other provider cannot be opened until then
        <div inert={busy} className="space-y-4">
          <Tabs<PaymentProvider>
            label="To'lov tizimi"
            value={provider}
            onChange={switchProvider}
            items={(["click", "payme"] as const).map((p) => ({ id: p, label: PROVIDER_LABELS[p] }))}
          />

          <div className="space-y-3">
            <p className="flex items-center justify-between gap-2 text-sm text-mute">
              {PROVIDER_LABELS[provider]} holati
              <Badge tone={current?.is_active ? "paid" : "plain"}>
                {current?.is_active ? "Yoqilgan" : "O'chirilgan"}
              </Badge>
            </p>

            <Field label={idText[0]} hint={idText[1]}>
              <Input value={form.merchant_id} onChange={(e) => setForm({ ...form, merchant_id: e.target.value })} />
            </Field>
            {provider === "click" && (
              <Field label="Xizmat raqami" hint="Kabinetda «Service ID» deb yozilgan">
                <Input value={form.service_id} onChange={(e) => setForm({ ...form, service_id: e.target.value })} />
              </Field>
            )}
            <Field label={keyText[0]} hint={keyText[1]}>
              <Input
                type="password"
                autoComplete="off"
                value={form.secret_key}
                placeholder={current?.has_secret_key ? "Saqlangan. O'zgartirish uchun yangisini kiriting" : ""}
                onChange={(e) => setForm({ ...form, secret_key: e.target.value })}
                className="placeholder:text-[13px] placeholder:tracking-tight"
              />
            </Field>

            {provider === "payme" && (
              <Switch
                label="Sinov kassasi"
                hint="Haqiqiy pul o'tmaydi: checkout.test.paycom.uz"
                checked={form.test_mode}
                onChange={(test_mode) => setForm({ ...form, test_mode })}
              />
            )}
            <Switch
              label="Ijarachilarga ko'rsatish"
              hint={`Yoqilsa, ijarachida ${PROVIDER_LABELS[provider]} tugmasi chiqadi`}
              checked={form.is_active}
              onChange={(is_active) => setForm({ ...form, is_active })}
            />
          </div>

          {current && (
            <div className="space-y-3 border-t border-line pt-3">
              <h3 className="text-[15px] font-semibold">
                {PROVIDER_LABELS[provider]} kabinetiga kiritiladigan manzillar
              </h3>
              {ADDRESSES.map(([field, name, original]) => {
                const value = current.webhook_urls[field];
                // Keyed by provider too, so that a check mark does not carry over to the other tab
                return (
                  value && <AddressRow key={`${provider} ${field}`} name={name} original={original} value={value} />
                );
              })}
            </div>
          )}

          {error && <Notice tone="debt">{error}</Notice>}

          <Button
            look="main"
            size="l"
            wide
            state={stateOf(provider)}
            doneLabel="Saqlandi"
            disabled={!form.merchant_id}
            onClick={handleSave}
          >
            Saqlash
          </Button>
        </div>
      )}
    </Card>
  );
}
