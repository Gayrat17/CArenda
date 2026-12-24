"use client";

import React, { useState } from "react";
import { Trash2 } from "lucide-react";
import { ApiError, deleteCar, updateCar } from "@/lib/api";
import { CarDetail, CarUpdatePayload } from "@/types/fleet";
import { UzbekLicensePlateInput } from "@/components/UzbekLicensePlateInput";
import { Button } from "@/components/ui/Button";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Field, Input, InputWithSign, Textarea } from "@/components/ui/Field";
import { Notice } from "@/components/ui/Notice";
import { Presence } from "@/components/ui/Presence";
import { Sheet } from "@/components/ui/Sheet";
import { useAction } from "@/lib/useAction";
import { carYearProblem, formatMoneyInput, getUzbekPlateInfo, moneyField, parseMoneyValue } from "@/lib/utils";

interface CarEditSheetProps {
  car: CarDetail;
  onClose: () => void;
  /** Reloads the car's window and the page behind it. */
  onSaved: () => Promise<void>;
  onDeleted: () => void;
}

type Errors = { name?: string; plate?: string; year?: string };

/** What is wrong with a plate, or null. */
function plateProblem(plate: string): string | null {
  if (!plate.trim()) return "Davlat raqamini kiriting.";
  const info = getUzbekPlateInfo(plate);
  if (info.hasRegion && !info.isRegionValid) return "Davlat raqamida mavjud bo'lmagan hudud kodi kiritildi.";
  if (!info.isValid) return "Davlat raqami formati noto'g'ri. Namuna: 01 A 777 AA yoki 01 777 AAA";
  return null;
}

export function CarEditSheet({ car, onClose, onSaved, onDeleted }: CarEditSheetProps) {
  // What the window opened with; a refresh behind it must not count as typing
  const [initial] = useState(() => ({
    name: car.name,
    plate: car.plate_number,
    year: car.year ? String(car.year) : "",
    notes: car.notes || "",
    price: moneyField(car.default_price),
  }));
  const [form, setForm] = useState(initial);
  const [errors, setErrors] = useState<Errors>({});
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const save = useAction<"save">();
  const remove = useAction<"delete">();

  // The price of a rented car is the contract's
  const hasPrice = car.status !== "rented";
  const canDelete = !car.active_contract && car.past_contracts.length === 0;

  const changed = {
    name: form.name.trim() !== initial.name.trim(),
    plate: form.plate !== initial.plate,
    year: form.year.trim() !== initial.year,
    notes: form.notes.trim() !== initial.notes.trim(),
    price: hasPrice && parseMoneyValue(form.price) !== parseMoneyValue(initial.price),
  };
  const isDirty = Object.values(changed).some(Boolean);

  const change = (key: keyof typeof form, value: string) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    setErrors((prev) => ({ ...prev, [key]: undefined }));
  };

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    if (save.busy) return;

    // Only what was changed is checked and sent
    const found: Errors = {};
    const payload: CarUpdatePayload = {};
    if (changed.name) {
      if (form.name.trim()) payload.name = form.name.trim();
      else found.name = "Mashina nomini kiriting.";
    }
    if (changed.plate) {
      const problem = plateProblem(form.plate);
      if (problem) found.plate = problem;
      else payload.plate_number = form.plate.trim();
    }
    if (changed.year) {
      const problem = carYearProblem(form.year);
      if (problem) found.year = problem;
      else payload.year = Number(form.year.trim()) || null;
    }
    if (changed.notes) payload.notes = form.notes.trim();
    if (changed.price) payload.default_price = parseMoneyValue(form.price);

    setErrors(found);
    if (Object.keys(found).length > 0) return;
    if (Object.keys(payload).length === 0) {
      onClose();
      return;
    }

    const fallback = "Mashinani saqlashda xatolik yuz berdi.";
    void save.run("save", {
      request: async () => {
        await updateCar(car.id, payload);
        await onSaved();
      },
      onDone: onClose,
      fallback,
      onError: (err) => {
        const message = err instanceof Error && err.message ? err.message : fallback;
        // The server's refusal of a plate belongs under its field
        if (err instanceof ApiError && err.status === 400 && /davlat raqam/i.test(message)) {
          setErrors({ plate: message });
        } else save.setError(message);
      },
    });
  };

  const handleDelete = () =>
    void remove.run("delete", {
      request: () => deleteCar(car.id),
      onDone: () => {
        setConfirmingDelete(false);
        onDeleted();
      },
      fallback: "Mashinani o'chirishda xatolik yuz berdi.",
    });

  return (
    <>
      <Sheet
        tall
        title="Mashinani tahrirlash"
        busy={save.busy}
        guarded={isDirty}
        onSubmit={handleSubmit}
        onClose={onClose}
        footer={
          <>
            {save.error && (
              <Notice tone="debt" className="mb-2">
                {save.error}
              </Notice>
            )}
            <div className="grid grid-cols-2 gap-2">
              <Button size="l" disabled={save.busy} onClick={onClose}>
                Bekor qilish
              </Button>
              <Button type="submit" size="l" look="main" state={save.stateOf("save")} doneLabel="Saqlandi">
                Saqlash
              </Button>
            </div>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="Mashina nomi" error={errors.name}>
            <Input value={form.name} maxLength={100} autoComplete="off" onChange={(e) => change("name", e.target.value)} />
          </Field>
          <Field label="Davlat raqami" error={errors.plate}>
            <UzbekLicensePlateInput value={form.plate} onChange={(value) => change("plate", value)} />
          </Field>
          <Field label="Yili (ixtiyoriy)" error={errors.year}>
            <Input inputMode="numeric" maxLength={4} value={form.year} onChange={(e) => change("year", e.target.value)} />
          </Field>
          {hasPrice && (
            <Field label="Narxi">
              <InputWithSign
                before="$"
                inputMode="decimal"
                value={form.price}
                onChange={(e) => change("price", formatMoneyInput(e.target.value))}
              />
            </Field>
          )}
          <Field label="Izoh (ixtiyoriy)">
            <Textarea rows={3} value={form.notes} onChange={(e) => change("notes", e.target.value)} />
          </Field>
        </div>

        {canDelete && (
          <Button
            look="danger"
            size="l"
            wide
            icon={Trash2}
            className="mt-6"
            onClick={() => {
              remove.setError(null);
              setConfirmingDelete(true);
            }}
          >
            Mashinani o&apos;chirish
          </Button>
        )}
      </Sheet>

      <Presence>
        {confirmingDelete && (
          <ConfirmSheet
            look="danger"
            title="Mashina o'chirilsinmi?"
            text={`${car.name} (${car.plate_number}) ro'yxatdan o'chiriladi. Buni qaytarib bo'lmaydi.`}
            confirmLabel="O'chirish"
            busy={remove.busy}
            error={remove.error}
            onConfirm={handleDelete}
            onClose={() => setConfirmingDelete(false)}
          />
        )}
      </Presence>
    </>
  );
}
