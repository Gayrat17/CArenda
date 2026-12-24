"use client";

import React, { useState } from "react";
import { Copy, ExternalLink } from "lucide-react";
import { PaymentSettings } from "@/types/subscription";
import { createSubscriptionRequest } from "@/lib/api";
import { PaymentProvider } from "@/lib/payments";
import { useAction } from "@/lib/useAction";
import { useCopy } from "@/lib/useCopy";
import { formatSum } from "@/lib/utils";
import { OnlinePayButtons } from "@/components/OnlinePayButtons";
import { Button, buttonClass } from "@/components/ui/Button";
import { Field, Input } from "@/components/ui/Field";
import { Notice } from "@/components/ui/Notice";
import { Sheet } from "@/components/ui/Sheet";

interface SubscriptionPaymentModalProps {
  planType: "standard";
  planName: string;
  planPrice: number;
  paymentSettings: PaymentSettings | null;
  onClose: () => void;
  /** `askedDetails`: nothing was paid, the request only asks how to pay. */
  onSuccess: (askedDetails?: boolean) => void;
  /** Called when a Click/Payme payment is confirmed (no admin review needed). */
  onOnlinePaid?: () => void;
}

const CLICK_URL = process.env.NEXT_PUBLIC_CLICK_P2P_URL || "";
const PAYME_URL = process.env.NEXT_PUBLIC_PAYME_P2P_URL || "";

function openLink(url: string) {
  const tg = window.Telegram?.WebApp;
  if (typeof tg?.openLink === "function") tg.openLink(url);
  else window.open(url, "_blank");
}

/** How to pay for the plan, and the request that tells the admin about the payment. */
export function SubscriptionPaymentModal({
  planType,
  planName,
  planPrice,
  paymentSettings,
  onClose,
  onSuccess,
  onOnlinePaid,
}: SubscriptionPaymentModalProps) {
  const [note, setNote] = useState("");
  // null until the list of online providers has loaded.
  const [providers, setProviders] = useState<PaymentProvider[] | null>(null);
  const { copied, copy } = useCopy();
  const { run, stateOf, busy, error } = useAction<"send">();

  const cardNumber = paymentSettings?.card_number || process.env.NEXT_PUBLIC_ADMIN_CARD_NUMBER || "";
  const cardHolder = paymentSettings?.card_holder || process.env.NEXT_PUBLIC_ADMIN_CARD_HOLDER || "";
  const qrImage = paymentSettings?.paynet_qr_image || "";
  const supportTelegram = paymentSettings?.support_telegram?.replace("@", "");
  const links = [
    { name: "Paynet", url: paymentSettings?.paynet_url || process.env.NEXT_PUBLIC_PAYNET_P2P_URL || "" },
    { name: "Click", url: CLICK_URL },
    { name: "Payme", url: PAYME_URL },
  ].filter(({ url }) => url);

  // There is nowhere to pay to: the request then asks the admin for the details.
  const noDetails = links.length === 0 && !qrImage && !cardNumber && providers?.length === 0;

  const handleSend = () =>
    void run("send", {
      request: () =>
        createSubscriptionRequest({
          plan_type: planType,
          amount: planPrice,
          // The admin must not take such a request for a payment already made.
          note: noDetails
            ? ["Hali to'lanmagan: to'lov ma'lumotlari so'raldi.", note.trim()].filter(Boolean).join(" ")
            : note.trim(),
        }),
      onDone: () => onSuccess(noDetails),
      fallback: "So'rovni yuborib bo'lmadi. Qaytadan urinib ko'ring.",
    });

  return (
    <Sheet
      title={`${planName} tarif`}
      subtitle={<span className="num">{formatSum(planPrice)} so&apos;m, 30 kunga</span>}
      busy={busy}
      guarded={note.trim() !== ""}
      onClose={onClose}
      onSubmit={(e) => {
        e.preventDefault();
        handleSend();
      }}
      footer={
        <Button type="submit" size="l" look="main" wide state={stateOf("send")} doneLabel="Yuborildi">
          {noDetails ? "So'rov yuborish" : "To'lov qildim"}
        </Button>
      }
    >
      <div className="space-y-4">
        {/* Click / Payme: paid online, the subscription turns on by itself */}
        <OnlinePayButtons
          purpose="subscription"
          title="Onlayn to'lasangiz, obuna darhol yoqiladi"
          className="rounded-control bg-soft p-3.5"
          onPaid={() => (onOnlinePaid ?? onSuccess)()}
          onProviders={setProviders}
        />

        {links.length > 0 && (
          <div className="grid gap-2">
            {links.map(({ name, url }) => (
              <Button key={name} look="second" size="l" wide icon={ExternalLink} onClick={() => openLink(url)}>
                {name} orqali to&apos;lash
              </Button>
            ))}
          </div>
        )}

        {qrImage && (
          <div className="rounded-control bg-soft p-4 text-center">
            <p className="font-semibold">Paynet QR kodi</p>
            {/* White in both looks: a scanner needs the contrast */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={qrImage} alt="Paynet QR kodi" className="mx-auto my-3 size-48 rounded-control bg-[#fff] object-contain p-2.5" />
            <p className="text-sm text-mute">Paynet ilovasida skanerlab to&apos;lang.</p>
          </div>
        )}

        {cardNumber && (
          <div className="on-soft rounded-control bg-soft p-3.5">
            <p className="text-sm text-mute">Karta raqami (Humo yoki Uzcard)</p>
            <p className="num mt-1 text-xl leading-tight font-bold tracking-wide select-all">{cardNumber}</p>
            {cardHolder && <p className="mt-1 text-[15px]">{cardHolder}</p>}
            <Button
              wide
              icon={Copy}
              className="mt-3"
              state={copied ? "done" : undefined}
              doneLabel="Nusxalandi"
              onClick={() => copy(cardNumber.replace(/\s+/g, ""))}
            >
              Raqamni nusxalash
            </Button>
          </div>
        )}

        {noDetails && (
          <Notice
            tone="warn"
            title="To'lov ma'lumotlari hali kiritilmagan"
            action={
              supportTelegram && (
                <a
                  href={`https://t.me/${supportTelegram}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={buttonClass({ look: "card", size: "s" })}
                >
                  Administratorga yozish
                </a>
              )
            }
          >
            So&apos;rov yuboring: administrator siz bilan bog&apos;lanib, qanday to&apos;lashni aytadi.
          </Notice>
        )}

        <Field
          label={noDetails ? "Izoh (ixtiyoriy)" : "Chek raqami yoki izoh (ixtiyoriy)"}
          hint={
            noDetails
              ? undefined
              : "To'lagach, «To'lov qildim» tugmasini bosing. Administrator to'lovni tekshirib, obunani 30 kunga yoqadi."
          }
        >
          <Input
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder={noDetails ? "Qachon qo'ng'iroq qilish qulay" : "Paynet cheki raqami"}
          />
        </Field>

        {error && <Notice tone="debt">{error}</Notice>}
      </div>
    </Sheet>
  );
}
