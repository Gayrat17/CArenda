"use client";

import React from "react";
import { Contract } from "@/types/fleet";
import { isOpen } from "@/components/PaymentSchedule";
import { Button } from "@/components/ui/Button";

interface ContractActionsProps {
  contract: Contract;
  onCloseContract: () => void;
}

/** What can be done with a running contract as a whole, at the bottom of its window. */
export function ContractActions({ contract, onCloseContract }: ContractActionsProps) {
  // One that is paid in full is finished with the button at the top
  if (!contract.payments.some(isOpen)) return null;

  return (
    <Button look="danger" size="l" wide className="mt-5" onClick={onCloseContract}>
      Shartnomani yopish
    </Button>
  );
}
