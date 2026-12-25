import React from "react";
import { ClientContract } from "@/types/fleet";
import { Badge } from "@/components/ui/Badge";

interface ClosedBadgeProps {
  /** Missing where only the mark is known (a renter's list of contracts). */
  cancelledAmount?: string;
  transferredOn: string | null;
}

/** How a contract ended: the car went to the renter, paid in full, or closed with a debt cancelled. */
export function ClosedBadge({ cancelledAmount, transferredOn }: ClosedBadgeProps) {
  if (transferredOn) return <Badge tone="paid">Ijarachiga o&apos;tgan</Badge>;
  return Number(cancelledAmount) === 0 ? <Badge tone="paid">Yakunlangan</Badge> : <Badge>Yopilgan</Badge>;
}

/** The same in the renter's own pages; a running contract has none. */
export function MyClosedBadge({ contract }: { contract: ClientContract }) {
  if (contract.transferred_on) return <Badge tone="paid">Sizga o&apos;tgan</Badge>;
  return contract.is_active ? null : <Badge>Yopilgan</Badge>;
}
