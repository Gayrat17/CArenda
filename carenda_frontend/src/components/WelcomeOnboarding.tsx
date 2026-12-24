"use client";

import React, { useEffect, useRef, useState } from "react";
import { Bell, Car } from "lucide-react";
import { cx } from "@/lib/cx";
import { formatUSD } from "@/lib/utils";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Meter } from "@/components/ui/Meter";

interface WelcomeOnboardingProps {
  onComplete: () => void;
}

/** A finger must move this far for the next slide. */
const SWIPE_MIN = 50;

const Sample = ({ className, children }: { className?: string; children: React.ReactNode }) => (
  <div className={cx("w-full rounded-control bg-card p-3.5 text-left shadow-card", className)}>{children}</div>
);

/** The slides show the app itself, with made-up names and sums. */
const SLIDES: { title: string; text: string; picture: React.ReactNode }[] = [
  {
    title: "Mashinalar ijarasi bitta joyda",
    text: "Mashinalar, shartnomalar va to'lovlar hisobi. Daftar va Excel jadvallari kerak bo'lmaydi.",
    picture: (
      <>
        {[
          { name: "Chevrolet Cobalt", plate: "01 A 123 BC", badge: <Badge tone="paid">Faol</Badge> },
          { name: "Chevrolet Gentra", plate: "01 B 456 CD", badge: <Badge tone="paid">Faol</Badge> },
          { name: "Kia K5", plate: "10 C 789 DE", badge: <Badge tone="brand">Bo&apos;sh</Badge> },
        ].map(({ name, plate, badge }) => (
          <Sample key={plate} className="flex items-center gap-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-[10px] bg-brand-soft text-brand-ink">
              <Car className="size-5" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate font-semibold">{name}</span>
              <span className="num block text-sm text-mute">{plate}</span>
            </span>
            {badge}
          </Sample>
        ))}
      </>
    ),
  },
  {
    title: "Kim qarzdorligi darhol ko'rinadi",
    text: "Oylik to'lovlar jadvali o'zi tuziladi. To'lov kuni yaqinlashsa yoki o'tib ketsa, bot eslatib turadi.",
    picture: (
      <>
        <Sample>
          <p className="text-sm text-mute">Muddati o&apos;tgan</p>
          <p className="num mt-0.5 text-[28px] leading-tight font-bold tracking-[-.02em] text-debt">{formatUSD(900)}</p>
          <p className="mt-1 text-sm text-mute">2 ta ijarachi</p>
        </Sample>
        <Sample className="flex gap-3">
          <span className="grid size-10 shrink-0 place-items-center rounded-full bg-brand text-white">
            <Bell className="size-5" />
          </span>
          <span className="min-w-0">
            <span className="block font-semibold">Carenda bot</span>
            <span className="block text-sm leading-snug text-mute">Ertaga oylik to&apos;lov kuni. Summa: {formatUSD(450)}</span>
          </span>
        </Sample>
      </>
    ),
  },
  {
    title: "Ijarachi ham hammasini ko'radi",
    text: "Ijarachi o'z shartnomasi, to'lovlar tarixi va qolgan summani telefonida istalgan vaqtda ko'radi.",
    picture: (
      <Sample className="p-4">
        <p className="font-semibold">Chevrolet Cobalt</p>
        <p className="mt-3 flex justify-between gap-3 text-sm text-mute">
          <span>To&apos;langan</span>
          <span>Qoldiq</span>
        </p>
        <p className="num mt-0.5 flex justify-between gap-3 text-xl leading-tight font-bold">
          <span className="text-paid">{formatUSD(4200)}</span>
          <span>{formatUSD(3000)}</span>
        </p>
        <Meter part={7 / 12} className="mt-3" />
        <p className="mt-3 border-t border-line pt-3 text-sm text-mute">12 oydan 7 oyi to&apos;langan</p>
      </Sample>
    ),
  },
];

/** What Carenda is, in three slides: shown once, before the first registration. */
export function WelcomeOnboarding({ onComplete }: WelcomeOnboardingProps) {
  const [current, setCurrent] = useState(0);
  const touchX = useRef<number | null>(null);
  const isLast = current === SLIDES.length - 1;

  const move = (by: 1 | -1) => setCurrent((prev) => Math.min(SLIDES.length - 1, Math.max(0, prev + by)));

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight") move(1);
      else if (e.key === "ArrowLeft") move(-1);
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  return (
    <div
      onTouchStart={(e) => {
        touchX.current = e.targetTouches[0].clientX;
      }}
      onTouchEnd={(e) => {
        const distance = (touchX.current ?? 0) - e.changedTouches[0].clientX;
        touchX.current = null;
        if (Math.abs(distance) > SWIPE_MIN) move(distance > 0 ? 1 : -1);
      }}
      className="mx-auto flex min-h-app w-full max-w-md flex-col overflow-hidden bg-page px-3.5 pt-3 pb-[calc(1rem+var(--safe-bottom))] text-ink select-none"
    >
      <header className="flex min-h-9 items-center justify-between">
        <span className="flex items-center gap-2 text-lg font-bold tracking-[-.01em]">
          <span className="grid size-8 place-items-center rounded-[10px] bg-brand text-white">
            <Car className="size-[18px]" aria-hidden="true" />
          </span>
          Carenda
        </span>
        {!isLast && (
          <Button size="s" look="ghost" onClick={onComplete}>
            O&apos;tkazib yuborish
          </Button>
        )}
      </header>

      <div className="-mx-3.5 flex flex-1 items-center py-4">
        <div
          className="flex w-full transition-[translate] duration-[420ms] ease-slide"
          style={{ translate: `${current * -100}%` }}
        >
          {SLIDES.map(({ title, text, picture }, index) => (
            <section key={title} aria-hidden={index !== current} className="w-full shrink-0 px-3.5 text-center">
              <div
                aria-hidden="true"
                className={cx(
                  "mx-auto flex h-72 max-w-sm flex-col justify-center gap-2.5 rounded-[28px] bg-brand-soft p-5",
                  index === current && "enter"
                )}
              >
                {picture}
              </div>
              <h1 className="mx-auto mt-7 max-w-[320px] text-[25px] leading-[1.2] font-bold tracking-[-.02em] text-balance">
                {title}
              </h1>
              <p className="mx-auto mt-2.5 max-w-[330px] text-base leading-relaxed text-mute">{text}</p>
            </section>
          ))}
        </div>
      </div>

      <footer className="space-y-2">
        <div className="flex justify-center">
          {SLIDES.map(({ title }, index) => (
            <button
              key={title}
              type="button"
              aria-label={`${index + 1}-sahifa`}
              aria-current={index === current || undefined}
              onClick={() => setCurrent(index)}
              className="grid size-9 cursor-pointer place-items-center"
            >
              <span
                className={cx(
                  "h-2 rounded-full transition-[width,background-color] duration-300 ease-soft",
                  index === current ? "w-6 bg-brand" : "w-2 bg-[color-mix(in_srgb,var(--mute)_35%,transparent)]"
                )}
              />
            </button>
          ))}
        </div>
        <Button look="main" size="l" wide onClick={() => (isLast ? onComplete() : move(1))}>
          {isLast ? "Boshlash" : "Keyingisi"}
        </Button>
      </footer>
    </div>
  );
}
