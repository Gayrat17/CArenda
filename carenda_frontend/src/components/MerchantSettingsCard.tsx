"use client";

import React, { useEffect, useState } from "react";
import { AlertCircle, Check, Copy, Loader2, Wallet } from "lucide-react";
import {
  MerchantAccount,
  PaymentProvider,
  PROVIDER_LABELS,
  getMerchantAccounts,
  saveMerchantAccount,
} from "@/lib/payments";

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

const inputClass =
  "w-full px-3.5 py-2.5 text-sm bg-white border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500";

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

function CopyRow({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div>
      <span className="block text-[11px] font-medium text-slate-500 mb-0.5">{label}</span>
      <div className="flex items-center gap-2">
        <code className="flex-1 min-w-0 truncate text-[11px] bg-slate-50 border border-slate-200 rounded-lg px-2 py-1.5">
          {value}
        </code>
        <button
          type="button"
          aria-label="Nusxalash"
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(value);
              setCopied(true);
              setTimeout(() => setCopied(false), 1500);
            } catch {
              // clipboard not available
            }
          }}
          className="p-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-600"
        >
          {copied ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
        </button>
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
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getMerchantAccounts()
      .then((list) => {
        setAccounts(list);
        setForm(toForm(list.find((a) => a.provider === "click")));
      })
      .catch(() => setError("To'lov sozlamalarini yuklab bo'lmadi."))
      .finally(() => setLoading(false));
  }, []);

  const current = accounts.find((a) => a.provider === provider);

  const switchProvider = (p: PaymentProvider) => {
    setProvider(p);
    setForm(toForm(accounts.find((a) => a.provider === p)));
    setError(null);
    setSaved(false);
  };

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    setSaved(false);
    try {
      const payload = {
        provider,
        merchant_id: form.merchant_id,
        service_id: provider === "click" ? form.service_id : "",
        test_mode: form.test_mode,
        is_active: form.is_active,
        ...(form.secret_key ? { secret_key: form.secret_key } : {}),
      };
      const acc = await saveMerchantAccount(payload);
      setAccounts((prev) => [...prev.filter((a) => a.provider !== provider), acc]);
      setForm(toForm(acc));
      setSaved(true);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Saqlashda xatolik.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="bg-white p-5 rounded-2xl border border-slate-100 shadow-xs space-y-3">
      <div className="flex items-center gap-2">
        <Wallet className="w-4 h-4 text-blue-600" />
        <h3 className="text-xs font-bold text-slate-800 uppercase tracking-wide">
          Onlayn to&apos;lov qabul qilish
        </h3>
      </div>
      <p className="text-[12px] text-slate-500 leading-relaxed">
        Ijarachilar oylik to&apos;lovni Click yoki Payme orqali to&apos;laydi, pul to&apos;g&apos;ridan-to&apos;g&apos;ri
        sizning kassangizga tushadi va to&apos;lov avtomatik belgilanadi.
      </p>

      {loading ? (
        <div className="flex justify-center py-4">
          <Loader2 className="w-5 h-5 animate-spin text-slate-400" />
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2">
            {(["click", "payme"] as PaymentProvider[]).map((p) => {
              const acc = accounts.find((a) => a.provider === p);
              return (
                <button
                  key={p}
                  type="button"
                  onClick={() => switchProvider(p)}
                  className={`h-10 rounded-xl text-sm font-bold border transition ${
                    provider === p
                      ? "bg-blue-600 text-white border-blue-600"
                      : "bg-white text-slate-700 border-slate-200"
                  }`}
                >
                  {PROVIDER_LABELS[p]}
                  {acc?.is_active ? " ✓" : ""}
                </button>
              );
            })}
          </div>

          <div className="space-y-2.5">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                {provider === "click" ? "Merchant ID" : "Kassa ID (merchant)"}
              </label>
              <input
                className={inputClass}
                value={form.merchant_id}
                onChange={(e) => setForm({ ...form, merchant_id: e.target.value })}
              />
            </div>
            {provider === "click" && (
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Service ID</label>
                <input
                  className={inputClass}
                  value={form.service_id}
                  onChange={(e) => setForm({ ...form, service_id: e.target.value })}
                />
              </div>
            )}
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                {provider === "click" ? "Secret key" : "Kassa kaliti"}
              </label>
              <input
                type="password"
                autoComplete="off"
                className={inputClass}
                value={form.secret_key}
                placeholder={current?.has_secret_key ? "Saqlangan — o'zgartirish uchun kiriting" : ""}
                onChange={(e) => setForm({ ...form, secret_key: e.target.value })}
              />
            </div>
            {provider === "payme" && (
              <label className="flex items-center gap-2 text-xs text-slate-700">
                <input
                  type="checkbox"
                  checked={form.test_mode}
                  onChange={(e) => setForm({ ...form, test_mode: e.target.checked })}
                />
                Test kassa (checkout.test.paycom.uz)
              </label>
            )}
            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={form.is_active}
                onChange={(e) => setForm({ ...form, is_active: e.target.checked })}
              />
              Faol (ijarachilarga tugma ko&apos;rinadi)
            </label>
          </div>

          {current && (
            <div className="space-y-2 pt-1">
              <p className="text-[11px] font-semibold text-slate-600">
                {PROVIDER_LABELS[provider]} kabinetiga shu manzillarni kiriting:
              </p>
              {current.webhook_urls.prepare_url && (
                <CopyRow label="Prepare URL" value={current.webhook_urls.prepare_url} />
              )}
              {current.webhook_urls.complete_url && (
                <CopyRow label="Complete URL" value={current.webhook_urls.complete_url} />
              )}
              {current.webhook_urls.endpoint_url && (
                <CopyRow label="Endpoint URL" value={current.webhook_urls.endpoint_url} />
              )}
            </div>
          )}

          {error && (
            <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-xs rounded-xl flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <button
            type="button"
            onClick={handleSave}
            disabled={saving || !form.merchant_id}
            className="w-full h-11 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-sm font-bold flex items-center justify-center gap-2 disabled:opacity-60"
          >
            {saving && <Loader2 className="w-4 h-4 animate-spin" />}
            {saved ? "Saqlandi ✓" : `${PROVIDER_LABELS[provider]} sozlamalarini saqlash`}
          </button>
        </>
      )}
    </div>
  );
}
