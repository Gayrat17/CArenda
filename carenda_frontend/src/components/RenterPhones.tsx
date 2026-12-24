import React from "react";
import { Phone } from "lucide-react";
import { buttonClass } from "@/components/ui/Button";
import { cleanPhoneNumber, showPhone } from "@/lib/utils";

function CallLink({ phone, label }: { phone: string; label: string }) {
  return (
    <a href={`tel:${cleanPhoneNumber(phone)}`} className={buttonClass({ square: true })} title={label} aria-label={label}>
      <Phone className="size-5" aria-hidden="true" />
    </a>
  );
}

interface RenterPhonesProps {
  /** Left out where the window's title is already the name. */
  name?: string;
  phone: string;
  secondPhone?: string;
  /** More lines of the same block. */
  children?: React.ReactNode;
}

/** A renter's numbers, each with a call button. */
export function RenterPhones({ name, phone, secondPhone, children }: RenterPhonesProps) {
  return (
    <div className="on-soft rounded-control bg-soft p-3.5">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          {name && <p className="text-base leading-tight font-semibold break-words capitalize">{name}</p>}
          <p className={name ? "num text-sm text-mute" : "num font-semibold"}>{showPhone(phone)}</p>
        </div>
        <CallLink phone={phone} label="Asosiy raqamga qo'ng'iroq qilish" />
      </div>

      {secondPhone && (
        <div className="mt-2.5 flex items-center justify-between gap-3 border-t border-line pt-2.5">
          <div className="min-w-0">
            <p className="text-[13px] text-mute">Qo&apos;shimcha raqam</p>
            <p className="num text-sm font-semibold">{showPhone(secondPhone)}</p>
          </div>
          <CallLink phone={secondPhone} label="Qo'shimcha raqamga qo'ng'iroq qilish" />
        </div>
      )}
      {children}
    </div>
  );
}
