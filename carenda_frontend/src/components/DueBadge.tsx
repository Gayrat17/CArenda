import React from "react";
import { Badge } from "@/components/ui/Badge";

/** How far a payment day is; `days` is negative once it has passed. */
export function DueBadge({ days }: { days: number }) {
  if (days < 0) return <Badge tone="debt">{-days} kun kechikdi</Badge>;
  if (days === 0) return <Badge tone="warn">Bugun</Badge>;
  return <Badge tone={days <= 7 ? "warn" : "plain"}>{days === 1 ? "Ertaga" : `${days} kun qoldi`}</Badge>;
}
