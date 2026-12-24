"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Phone, RefreshCw, UserPlus } from "lucide-react";
import { ApiError, getContractReminder, sendContractReminder } from "@/lib/api";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { cleanPhoneNumber } from "@/lib/utils";
import { ContractReminder } from "@/types/fleet";
import { RentLine } from "@/components/RentLine";
import { Button, buttonClass } from "@/components/ui/Button";
import { Notice } from "@/components/ui/Notice";
import { Sheet } from "@/components/ui/Sheet";
import { Loading, Skeleton } from "@/components/ui/Skeleton";

interface ReminderModalProps {
  contractId: number;
  renterName: string;
  carName: string;
  plate: string;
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

export function ReminderModal({
  contractId,
  renterName,
  carName,
  plate,
  phone,
  onClose,
  onDone,
  onInvite,
}: ReminderModalProps) {
  const [preview, setPreview] = useState<ContractReminder | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [changedNotice, setChangedNotice] = useState<string | null>(null);
  const [failure, setFailure] = useState<SendFailure | null>(null);
  const { run, stateOf, busy } = useAction<"send">();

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

  const handleSend = (text: string) => {
    setFailure(null);
    void run("send", {
      request: () => sendContractReminder(contractId, text),
      onDone: () => {
        onDone();
        onClose();
        notify("Eslatma yuborildi", "success", renterName);
      },
      fallback: "Eslatmani yuborib bo'lmadi.",
      onError: (err) => {
        const code = err instanceof ApiError ? err.code : undefined;
        const message = err instanceof Error ? err.message : "Eslatmani yuborib bo'lmadi.";
        if (code === "text_changed") {
          setChangedNotice(message);
          setPreview(null);
          loadPreview();
          return;
        }
        setFailure({
          message,
          // Not an ApiError means the server was not reached.
          canRetry: !(err instanceof ApiError) || code === "telegram_error",
          blocked: code === "blocked",
        });
        if (code === "sent_today" || code === "nothing_due") onDone();
      },
    });
  };

  let body: React.ReactNode;
  let footer: React.ReactNode;
  if (loadError) {
    body = <Notice tone="debt">{loadError}</Notice>;
    footer = (
      <Button
        look="main"
        size="l"
        wide
        icon={RefreshCw}
        onClick={() => {
          setLoadError(null);
          loadPreview();
        }}
      >
        Qayta urinish
      </Button>
    );
  } else if (!preview) {
    body = (
      <Loading>
        <Skeleton className="h-44" />
      </Loading>
    );
  } else if (preview.status === "ready") {
    const { text } = preview;
    body = (
      <>
        {changedNotice && (
          <Notice tone="warn" className="mb-3">
            {changedNotice}
          </Notice>
        )}
        {/* As it will look in the renter's chat with the bot */}
        <p className="animate-rise rounded-card rounded-bl-md bg-brand-soft px-4 py-3.5 text-[15px] leading-snug break-words whitespace-pre-line">
          {text}
        </p>
        <p className="mt-3 text-sm text-mute">
          Ijarachiga bot orqali boradi. Bitta to&apos;lov uchun kuniga bir marta yuboriladi.
        </p>
      </>
    );
    footer = (
      <>
        {failure && (
          <Notice tone="debt" className="mb-2.5">
            {failure.message}
          </Notice>
        )}
        {failure?.blocked && phone ? (
          <a href={`tel:${cleanPhoneNumber(phone)}`} className={buttonClass({ look: "main", size: "l", wide: true })}>
            <Phone className="size-5" aria-hidden="true" />
            Qo&apos;ng&apos;iroq qilish
          </a>
        ) : (
          <Button
            look="main"
            size="l"
            wide
            state={stateOf("send")}
            doneLabel="Yuborildi"
            disabled={failure !== null && !failure.canRetry}
            onClick={() => handleSend(text)}
          >
            Yuborish
          </Button>
        )}
      </>
    );
  } else {
    body = <p className="text-[15px] leading-relaxed">{preview.detail}</p>;
    footer =
      preview.status === "not_linked" ? (
        <Button look="main" size="l" wide icon={UserPlus} onClick={onInvite}>
          Ijarachi taklif qilish
        </Button>
      ) : (
        <Button size="l" wide onClick={onClose}>
          Yopish
        </Button>
      );
  }

  return (
    <Sheet
      title="Eslatma yuborish"
      subtitle={<RentLine renter={renterName} car={carName} plate={plate} />}
      busy={busy}
      onClose={onClose}
      footer={footer}
    >
      {body}
    </Sheet>
  );
}
