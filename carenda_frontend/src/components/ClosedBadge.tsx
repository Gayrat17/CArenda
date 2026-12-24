import React from "react";
import { Badge } from "@/components/ui/Badge";

/** How a contract ended: paid in full, or closed with a debt cancelled. */
export function ClosedBadge({ cancelledAmount }: { cancelledAmount: string }) {
  return Number(cancelledAmount) === 0 ? <Badge tone="paid">Yakunlangan</Badge> : <Badge>Yopilgan</Badge>;
}
