"use client";

import React, { useState } from "react";
import { updateDriver } from "@/lib/api";
import { Driver, DriverCreatePayload } from "@/types/fleet";
import { UzbekPhoneInput } from "@/components/UzbekPhoneInput";
import { Button } from "@/components/ui/Button";
import { Field, Input } from "@/components/ui/Field";
import { Notice } from "@/components/ui/Notice";
import { Sheet } from "@/components/ui/Sheet";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { cleanPhoneForBackend, showPhone, validateUzbekPhone } from "@/lib/utils";

interface RenterEditSheetProps {
  renter: Pick<Driver, "id" | "full_name" | "phone" | "secondary_phone" | "telegram_linked">;
  /** Reloads whatever shows the renter. */
  onSaved: () => Promise<unknown>;
  onClose: () => void;
}

/** True while nothing but the +998 is in the field. */
const isBlank = (phone: string) => phone.replace(/\D/g, "").replace(/^998/, "") === "";

/** What is wrong with a number, or null. */
function phoneProblem(phone: string): string | null {
  const info = validateUzbekPhone(phone);
  if (info.hasOperator && !info.isValidOperator) return "Noto'g'ri operator kodi kiritildi.";
  if (!info.isValid) return "Raqamni to'liq kiriting: +998 (XX) XXX-XX-XX.";
  return null;
}

export function RenterEditSheet({ renter, onSaved, onClose }: RenterEditSheetProps) {
  // What the window opened with; a refresh behind it must not count as typing
  const [initial] = useState(() => ({
    name: renter.full_name,
    phone: showPhone(renter.phone),
    second: showPhone(renter.secondary_phone || ""),
  }));
  const [name, setName] = useState(initial.name);
  const [phone, setPhone] = useState(initial.phone);
  const [second, setSecond] = useState(initial.second);
  const [errors, setErrors] = useState<{ name?: string; phone?: string; second?: string }>({});
  const { run, stateOf, busy, error } = useAction<"save">();

  const isNameChanged = name.trim() !== initial.name.trim();
  const isPhoneChanged = phone !== initial.phone;
  const isSecondChanged = second !== initial.second && !(isBlank(second) && isBlank(initial.second));

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;

    // Only what was changed is checked and sent: an old number must not block a new name
    const found: typeof errors = {};
    const payload: Partial<DriverCreatePayload> = {};
    if (isNameChanged) {
      if (name.trim()) payload.full_name = name.trim();
      else found.name = "Ismni kiriting.";
    }
    if (isPhoneChanged) {
      const problem = isBlank(phone) ? "Telefon raqamini kiriting." : phoneProblem(phone);
      if (problem) found.phone = problem;
      else payload.phone = cleanPhoneForBackend(phone);
    }
    if (isSecondChanged) {
      const problem = isBlank(second) ? null : phoneProblem(second);
      if (problem) found.second = problem;
      else payload.secondary_phone = cleanPhoneForBackend(second);
    }
    setErrors(found);
    if (Object.keys(found).length > 0) return;
    if (Object.keys(payload).length === 0) {
      onClose();
      return;
    }

    void run("save", {
      request: async () => {
        const saved = await updateDriver(renter.id, payload);
        await onSaved();
        return saved;
      },
      onDone: (saved) => {
        onClose();
        // The corrected number may be the one the renter wrote to the bot from
        if (!renter.telegram_linked && saved.telegram_linked) notify("Ijarachi Telegramga ulandi", "success");
      },
      fallback: "Ijarachini saqlashda xatolik yuz berdi.",
    });
  };

  return (
    <Sheet
      title="Ijarachini tahrirlash"
      busy={busy}
      guarded={isNameChanged || isPhoneChanged || isSecondChanged}
      onSubmit={handleSubmit}
      onClose={onClose}
      footer={
        <>
          {error && (
            <Notice tone="debt" className="mb-2">
              {error}
            </Notice>
          )}
          <div className="grid grid-cols-2 gap-2">
            <Button size="l" disabled={busy} onClick={onClose}>
              Bekor qilish
            </Button>
            <Button type="submit" size="l" look="main" state={stateOf("save")} doneLabel="Saqlandi">
              Saqlash
            </Button>
          </div>
        </>
      }
    >
      <div className="space-y-4">
        <Field label="Ism va familiya" error={errors.name}>
          <Input
            value={name}
            autoComplete="off"
            onChange={(e) => {
              setName(e.target.value);
              setErrors((prev) => ({ ...prev, name: undefined }));
            }}
          />
        </Field>
        <Field label="Telefon raqami" error={errors.phone}>
          <UzbekPhoneInput
            value={phone}
            onChange={(value) => {
              setPhone(value);
              setErrors((prev) => ({ ...prev, phone: undefined }));
            }}
          />
        </Field>
        <div>
          <Field label="Qo'shimcha telefon raqami" hint="Ixtiyoriy" error={errors.second}>
            <UzbekPhoneInput
              value={second}
              onChange={(value) => {
                setSecond(value);
                setErrors((prev) => ({ ...prev, second: undefined }));
              }}
            />
          </Field>
          {initial.second && !isBlank(second) && (
            <Button
              look="danger"
              size="s"
              className="mt-2"
              onClick={() => {
                setSecond("");
                setErrors((prev) => ({ ...prev, second: undefined }));
              }}
            >
              Raqamni o&apos;chirish
            </Button>
          )}
        </div>
      </div>
    </Sheet>
  );
}
