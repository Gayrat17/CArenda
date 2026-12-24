"use client";

import React, { useState } from "react";
import { Pencil } from "lucide-react";
import { Contract } from "@/types/fleet";
import { RenterEditSheet } from "@/components/RenterEditSheet";
import { RenterInvite } from "@/components/RenterInvite";
import { RenterPhones } from "@/components/RenterPhones";
import { UnlinkRenter } from "@/components/UnlinkRenter";
import { IconButton } from "@/components/ui/Button";
import { Presence } from "@/components/ui/Presence";

interface ContractRenterProps {
  contract: Contract;
  inviteLink?: string | null;
  /** Reloads the window and the page behind it. */
  onChanged: () => Promise<void>;
}

/** The renter of a running contract: phones and the Telegram link. */
export function ContractRenter({ contract, inviteLink, onChanged }: ContractRenterProps) {
  const [editing, setEditing] = useState(false);
  const driverId = contract.driver_id ?? contract.driver;

  return (
    <section className="mt-5">
      <div className="mb-2.5 flex items-center justify-between gap-2">
        <h3 className="font-semibold">Ijarachi</h3>
        <IconButton icon={Pencil} label="Ijarachini tahrirlash" size="s" onClick={() => setEditing(true)} />
      </div>
      <RenterPhones
        name={contract.driver_name}
        phone={contract.driver_phone}
        secondPhone={contract.driver_secondary_phone}
      >
        {contract.driver_telegram_linked && (
          <div className="mt-2.5 border-t border-line pt-2.5">
            <UnlinkRenter driverId={driverId} onDone={() => void onChanged()} />
          </div>
        )}
      </RenterPhones>

      {!contract.driver_telegram_linked && inviteLink && <RenterInvite inviteLink={inviteLink} hasContract />}

      <Presence>
        {editing && (
          <RenterEditSheet
            renter={{
              id: driverId,
              full_name: contract.driver_name,
              phone: contract.driver_phone,
              secondary_phone: contract.driver_secondary_phone,
              telegram_linked: Boolean(contract.driver_telegram_linked),
            }}
            onSaved={onChanged}
            onClose={() => setEditing(false)}
          />
        )}
      </Presence>
    </section>
  );
}
