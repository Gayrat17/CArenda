"use client";

import React, { useState } from "react";
import { Pencil, Phone, Plus } from "lucide-react";
import { unlinkDriverTelegram, updateDriver } from "@/lib/api";
import { Contract } from "@/types/fleet";
import { InviteLinkCard } from "@/components/InviteLinkCard";
import { UzbekPhoneInput } from "@/components/UzbekPhoneInput";
import { Button, buttonClass, IconButton } from "@/components/ui/Button";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Field } from "@/components/ui/Field";
import { Notice } from "@/components/ui/Notice";
import { Presence } from "@/components/ui/Presence";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { bringIntoView, cleanPhoneForBackend, cleanPhoneNumber, showPhone, validateUzbekPhone } from "@/lib/utils";

interface ContractRenterProps {
  contract: Contract;
  inviteLink?: string | null;
  /** Reloads the window and the page behind it. */
  onChanged: () => Promise<void>;
}

function CallLink({ phone, label }: { phone: string; label: string }) {
  return (
    <a
      href={`tel:${cleanPhoneNumber(phone)}`}
      className={buttonClass({ square: true })}
      title={label}
      aria-label={label}
    >
      <Phone className="size-5" aria-hidden="true" />
    </a>
  );
}

/** The renter: phones, the second one editable, and the Telegram link. */
export function ContractRenter({ contract, inviteLink, onChanged }: ContractRenterProps) {
  const [editing, setEditing] = useState(false);
  const [input, setInput] = useState("");
  const [inputError, setInputError] = useState<string | null>(null);
  const [unlinkOpen, setUnlinkOpen] = useState(false);
  const phone = useAction<"save">();
  const unlink = useAction<"unlink">();
  const second = contract.driver_secondary_phone;

  const openEditor = () => {
    setInput(second || "+998 ");
    setInputError(null);
    phone.setError(null);
    setEditing(true);
  };

  const changeInput = (value: string) => {
    setInput(value);
    setInputError(null);
  };

  const handleSave = () => {
    if (!contract.driver) return;
    const digits = input.replace(/\D/g, "");
    const national = digits.startsWith("998") ? digits.slice(3) : digits;

    let phoneToSave = "";
    if (national.length > 0) {
      const phoneInfo = validateUzbekPhone(input);
      if (phoneInfo.hasOperator && !phoneInfo.isValidOperator) {
        setInputError("Qo'shimcha telefon raqamida noto'g'ri operator kodi kiritildi.");
        return;
      }
      if (!phoneInfo.isValid) {
        setInputError("Raqamni to'liq kiriting: +998 (XX) XXX-XX-XX, yoki bo'sh qoldiring.");
        return;
      }
      phoneToSave = cleanPhoneForBackend(input);
    }

    void phone.run("save", {
      request: async () => {
        await updateDriver(contract.driver, { secondary_phone: phoneToSave });
        await onChanged();
      },
      onDone: () => setEditing(false),
      fallback: "Qo'shimcha raqamni saqlashda xatolik yuz berdi.",
    });
  };

  const handleUnlink = () => {
    const driverId = contract.driver_id ?? contract.driver;
    if (!driverId) return;
    void unlink.run("unlink", {
      request: () => unlinkDriverTelegram(driverId),
      onDone: (res) => {
        setUnlinkOpen(false);
        notify(res.detail || "Telegram bog'lanishi uzildi.", "success");
        void onChanged();
      },
      fallback: "Telegramdan uzishda xatolik yuz berdi.",
    });
  };

  return (
    <section className="mt-5">
      <h3 className="mb-2.5 font-semibold">Ijarachi</h3>
      <div className="on-soft rounded-control bg-soft p-3.5">
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <p className="text-base leading-tight font-semibold break-words capitalize">{contract.driver_name}</p>
            <p className="num text-sm text-mute">{showPhone(contract.driver_phone)}</p>
          </div>
          <CallLink phone={contract.driver_phone} label="Asosiy raqamga qo'ng'iroq qilish" />
        </div>

        {second ? (
          <div className="mt-2.5 flex items-center justify-between gap-2 border-t border-line pt-2.5">
            <div className="min-w-0">
              <p className="text-[13px] text-mute">Qo&apos;shimcha raqam</p>
              <p className="num text-sm font-semibold">{showPhone(second)}</p>
            </div>
            <div className="flex shrink-0 gap-2">
              <IconButton icon={Pencil} label="Qo'shimcha raqamni tahrirlash" onClick={openEditor} />
              <CallLink phone={second} label="Qo'shimcha raqamga qo'ng'iroq qilish" />
            </div>
          </div>
        ) : (
          !editing && (
            <Button look="ghost" size="s" icon={Plus} onClick={openEditor} className="mt-2 -ml-3">
              Qo&apos;shimcha raqam qo&apos;shish
            </Button>
          )
        )}

        {contract.driver_telegram_linked && (
          <div className="mt-2.5 flex items-center justify-between gap-2 border-t border-line pt-2.5">
            <p className="text-sm">Telegramga ulangan</p>
            <Button
              look="danger"
              size="s"
              onClick={() => {
                unlink.setError(null);
                setUnlinkOpen(true);
              }}
            >
              Uzish
            </Button>
          </div>
        )}
      </div>

      {editing && (
        <div ref={bringIntoView} className="mt-3 animate-rise scroll-mb-4">
          <Field label="Qo'shimcha telefon raqami" hint="Ixtiyoriy" error={inputError}>
            <UzbekPhoneInput value={input} onChange={changeInput} />
          </Field>
          {second && (
            <Button look="danger" size="s" disabled={phone.busy} onClick={() => changeInput("")} className="mt-2">
              Raqamni o&apos;chirish
            </Button>
          )}
          {phone.error && (
            <Notice tone="debt" className="mt-2">
              {phone.error}
            </Notice>
          )}
          <div className="mt-2 grid grid-cols-2 gap-2">
            <Button disabled={phone.busy} onClick={() => setEditing(false)}>
              Bekor qilish
            </Button>
            <Button look="main" state={phone.stateOf("save")} doneLabel="Saqlandi" onClick={handleSave}>
              Saqlash
            </Button>
          </div>
        </div>
      )}

      {!contract.driver_telegram_linked && inviteLink && (
        <div className="on-soft mt-3 rounded-control bg-soft p-3.5">
          <InviteLinkCard
            inviteLink={inviteLink}
            title="Ijarachi Telegramga ulanmagan"
            description="Unga taklif havolasini yuboring. Havolani ochgan ijarachining raqami shartnomadagi bilan bir xil bo'lsa, shartnoma unga ulanadi. Avval siz uzgan ijarachining so'rovini botda tasdiqlaysiz."
          />
        </div>
      )}

      <Presence>
        {unlinkOpen && (
          <ConfirmSheet
            look="danger"
            title="Telegramdan uzilsinmi?"
            text="Ijarachining Telegram akkaunti shartnomadan uziladi. Qayta ulash uchun unga taklif havolasini yuborasiz va so'rovini botda tasdiqlaysiz."
            confirmLabel="Uzish"
            busy={unlink.busy}
            error={unlink.error}
            onConfirm={handleUnlink}
            onClose={() => setUnlinkOpen(false)}
          />
        )}
      </Presence>
    </section>
  );
}
