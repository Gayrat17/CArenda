"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { BellRing, Loader2, Phone, Send, UserPlus, X } from "lucide-react";
import { ApiError, getContractReminder, sendContractReminder } from "@/lib/api";
import { notify } from "@/lib/notify";
import { cleanPhoneNumber } from "@/lib/utils";
import { ContractReminder } from "@/types/fleet";

interface ReminderModalProps {
  contractId: number;
  renterName: string;
  phone: string;
  onClose: () => void;
  /** The reminder state changed on the server: the list behind has to be reloaded. */
  onDone: () => void;
  onInvite: () => void;
}

interface SendFailure {
  message: string;
  canRetry: boolean;
  blocked: boolean;
}

const secondaryButton =
  "flex-1 py-2.5 px-4 text-sm font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-xl transition cursor-pointer disabled:opacity-50";
const primaryButton =
  "flex-1 flex items-center justify-center gap-1.5 py-2.5 px-4 text-sm font-semibold text-white bg-blue-600 hover:bg-blue-700 rounded-xl transition shadow-sm disabled:opacity-50 cursor-pointer";

export function ReminderModal({
  contractId,
  renterName,
  phone,
  onClose,
  onDone,
  onInvite,
}: ReminderModalProps) {
  const [preview, setPreview] = useState<ContractReminder | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [changedNotice, setChangedNotice] = useState<string | null>(null);
  const [failure, setFailure] = useState<SendFailure | null>(null);
  const [sending, setSending] = useState(false);
  // State alone updates too late to stop the second tap of a double tap.
  const sendingRef = useRef(false);

  const loadPreview = useCallback(
    () =>
      getContractReminder(contractId)
        .then(setPreview)
        .catch((err: unknown) => {
          setLoadError(err instanceof Error ? err.message : "Eslatmani yuklab bo'lmadi.");
        }),
    [contractId]
  );

  useEffect(() => {
    loadPreview();
  }, [loadPreview]);

  const handleSend = async () => {
    if (!preview || sendingRef.current) return;
    sendingRef.current = true;
    setSending(true);
    setFailure(null);
    try {
      await sendContractReminder(contractId, preview.text);
      notify("Eslatma yuborildi.", "success");
      onDone();
      onClose();
    } catch (err: unknown) {
      const code = err instanceof ApiError ? err.code : undefined;
      const message = err instanceof Error ? err.message : "Eslatmani yuborib bo'lmadi.";
      if (code === "text_changed") {
        setChangedNotice(message);
        setPreview(null);
        loadPreview();
      } else {
        setFailure({
          message,
          // Not an ApiError means the server was not reached.
          canRetry: !(err instanceof ApiError) || code === "telegram_error",
          blocked: code === "blocked",
        });
        if (code === "sent_today" || code === "nothing_due") onDone();
      }
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  };

  let body: React.ReactNode;
  if (loadError) {
    body = (
      <>
        <div role="alert" className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-xs rounded-xl break-words">
          {loadError}
        </div>
        <button
          type="button"
          onClick={() => {
            setLoadError(null);
            loadPreview();
          }}
          className={`w-full ${primaryButton}`}
        >
          Qayta urinish
        </button>
      </>
    );
  } else if (!preview) {
    body = (
      <div role="status" aria-label="Yuklanmoqda" className="flex justify-center py-8">
        <Loader2 className="w-6 h-6 text-blue-600 animate-spin" aria-hidden="true" />
      </div>
    );
  } else if (preview.status === "ready") {
    body = (
      <>
        {changedNotice && (
          <div role="alert" className="p-3 bg-amber-50 border border-amber-200 text-amber-900 text-xs rounded-xl">
            {changedNotice}
          </div>
        )}
        <p className="text-xs text-slate-600">Bot ijarachiga ({renterName}) shu xabarni yuboradi:</p>
        <div className="p-3.5 bg-slate-50 border border-slate-200 rounded-xl text-sm text-slate-800 whitespace-pre-wrap break-words max-h-[45vh] overflow-y-auto">
          {preview.text}
        </div>
        {failure && (
          <div role="alert" className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-xs rounded-xl">
            {failure.message}
          </div>
        )}
        {failure?.blocked && phone && (
          <a
            href={`tel:${cleanPhoneNumber(phone)}`}
            className="w-full flex items-center justify-center gap-1.5 py-2.5 px-4 text-sm font-semibold text-blue-600 bg-blue-50 hover:bg-blue-100 border border-blue-200 rounded-xl transition"
          >
            <Phone className="w-4 h-4" aria-hidden="true" />
            Qo&apos;ng&apos;iroq qilish
          </a>
        )}
        <div className="flex gap-3 pt-1">
          <button type="button" onClick={onClose} disabled={sending} className={secondaryButton}>
            Bekor qilish
          </button>
          <button
            type="button"
            onClick={handleSend}
            disabled={sending || (failure !== null && !failure.canRetry)}
            className={primaryButton}
          >
            <Send className="w-4 h-4" aria-hidden="true" />
            {sending ? "Yuborilmoqda..." : "Yuborish"}
          </button>
        </div>
      </>
    );
  } else {
    body = (
      <>
        <p className="text-sm text-slate-700 leading-relaxed">{preview.detail}</p>
        {preview.status === "not_linked" ? (
          <button type="button" onClick={onInvite} className={`w-full ${primaryButton}`}>
            <UserPlus className="w-4 h-4" aria-hidden="true" />
            Ijarachi taklif qilish
          </button>
        ) : (
          <button type="button" onClick={onClose} className={`w-full ${secondaryButton}`}>
            Yopish
          </button>
        )}
      </>
    );
  }

  return (
    <div role="dialog" aria-modal="true" className="fixed inset-0 z-[60] flex items-end sm:items-center justify-center bg-black/50 backdrop-blur-xs p-0 sm:p-4">
      <div className="w-full max-w-md bg-white rounded-t-3xl sm:rounded-2xl shadow-xl max-h-full overflow-y-auto pb-[var(--safe-bottom)] sm:pb-0 animate-in fade-in slide-in-from-bottom duration-200">
        <div className="flex items-center justify-between px-5 py-4 border-b border-slate-100">
          <div className="flex items-center gap-2">
            <div className="p-2 bg-blue-100 text-blue-700 rounded-full">
              <BellRing className="w-5 h-5" />
            </div>
            <h3 className="font-semibold text-slate-900 text-base">Eslatma yuborish</h3>
          </div>
          <button
            data-dialog-close
            type="button"
            aria-label="Yopish"
            onClick={onClose}
            className="p-2 text-slate-400 hover:text-slate-600 rounded-full hover:bg-slate-100"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-5 space-y-3">{body}</div>
      </div>
    </div>
  );
}
