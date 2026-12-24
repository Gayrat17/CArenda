import React from "react";
import { SearchX } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";

/** A search that matched nothing. */
export function NothingFound({ query, onClear }: { query: string; onClear: () => void }) {
  return (
    <Card>
      <EmptyState
        icon={SearchX}
        title="Hech narsa topilmadi"
        text={<span className="break-all">«{query.trim()}» bo&apos;yicha natija yo&apos;q.</span>}
        action={<Button onClick={onClear}>Qidiruvni tozalash</Button>}
      />
    </Card>
  );
}
