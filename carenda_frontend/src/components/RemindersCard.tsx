"use client";

import React, { useState } from "react";
import { ReminderSettings, User } from "@/types/fleet";
import { updateMe } from "@/lib/api";
import { notify } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Field, Select } from "@/components/ui/Field";
import { Notice } from "@/components/ui/Notice";
import { Switch } from "@/components/ui/Switch";

const HOURS = Array.from({ length: 15 }, (_, i) => i + 7);

/** The fields of `to` that differ from `from`. */
function changedFields(from: ReminderSettings, to: ReminderSettings): Partial<ReminderSettings> {
  return Object.fromEntries(Object.entries(to).filter(([key, value]) => from[key as keyof ReminderSettings] !== value));
}

interface RemindersCardProps {
  reminders: ReminderSettings;
  onSaved: (updatedUser: User) => void;
}

/** When the bot reminds of payments. */
export function RemindersCard({ reminders, onSaved }: RemindersCardProps) {
  const [form, setForm] = useState(reminders);
  const { run, stateOf, busy, error } = useAction<"save">();

  // Each reload of the user brings a new object: only the fields whose saved value has changed are taken over
  const [prev, setPrev] = useState(reminders);
  const moved = changedFields(prev, reminders);
  if (Object.keys(moved).length > 0) {
    setPrev(reminders);
    setForm({ ...form, ...moved });
  }

  const changes = changedFields(reminders, form);
  const set = (change: Partial<ReminderSettings>) => setForm({ ...form, ...change });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void run("save", {
      request: () => updateMe({ reminders: changes }),
      onDone: (updated) => {
        notify("Saqlandi", "success", "To'lov eslatmalari");
        onSaved(updated);
      },
      fallback: "Eslatma sozlamalarini saqlashda xatolik.",
    });
  };

  return (
    <form onSubmit={handleSubmit}>
      <Card className="space-y-4 p-4">
        <div>
          <h2 className="font-semibold">To&apos;lov eslatmalari</h2>
          <p className="mt-0.5 text-sm leading-snug text-mute">
            Bot ijarachilarga to&apos;lovni o&apos;zi eslatadi. Qachon eslatishni shu yerda tanlang.
          </p>
        </div>

        {/* The answer to "save" fills the fields again, so they wait for it */}
        <div inert={busy} className="space-y-4">
          <Field
            label="Yuborish vaqti"
            hint="Toshkent vaqti bilan. Bugungisi yuborilgan bo'lsa, yangi vaqt ertadan ishlaydi."
          >
            <Select value={form.hour} onChange={(e) => set({ hour: Number(e.target.value) })} className="num">
              {HOURS.map((hour) => (
                <option key={hour} value={hour}>
                  {String(hour).padStart(2, "0")}:00
                </option>
              ))}
            </Select>
          </Field>

          <Field label="To'lov kunidan oldin">
            <Select
              value={form.days_before}
              onChange={(e) => set({ days_before: Number(e.target.value) as ReminderSettings["days_before"] })}
            >
              {[1, 3, 5, 7].map((days) => (
                <option key={days} value={days}>
                  {days} kun oldin
                </option>
              ))}
              <option value={0}>Eslatilmasin</option>
            </Select>
          </Field>

          <Switch
            label="To'lov kuni"
            hint="Bugun to'lov kuni ekani eslatiladi"
            checked={form.on_due_day}
            onChange={(on_due_day) => set({ on_due_day })}
          />

          <Field label="Muddati o'tganda">
            <Select
              value={form.overdue_every}
              onChange={(e) => set({ overdue_every: Number(e.target.value) as ReminderSettings["overdue_every"] })}
            >
              <option value={1}>Har kuni</option>
              <option value={3}>3 kunda bir marta</option>
              <option value={7}>Haftada bir marta</option>
              <option value={0}>Eslatilmasin</option>
            </Select>
          </Field>

          <div className="border-t border-line pt-3">
            <Switch
              label="O'zimga kunlik ro'yxat"
              hint="Bugungi va muddati o'tgan to'lovlar botda sizga keladi"
              checked={form.daily_summary}
              onChange={(daily_summary) => set({ daily_summary })}
            />
          </div>
        </div>

        {form.days_before === 0 && !form.on_due_day && form.overdue_every === 0 && (
          <Notice tone="warn">
            Ijarachilarga avtomatik eslatma bormaydi. Qarzdorga «Eslatma yuborish» tugmasi bilan o&apos;zingiz eslata
            olasiz.
          </Notice>
        )}

        {error && <Notice tone="debt">{error}</Notice>}

        <Button
          type="submit"
          look="main"
          size="l"
          wide
          state={stateOf("save")}
          doneLabel="Saqlandi"
          // Not while "Saqlandi" is still shown: it would fade
          disabled={Object.keys(changes).length === 0 && !stateOf("save")}
        >
          Saqlash
        </Button>
      </Card>
    </form>
  );
}
