import { useEffect, useState } from "react";
import { motionMs } from "@/lib/motion";

/** Must cover the `.leaving` animation in globals.css. */
const LEAVING_MS = 1370;

interface Leaving<T> {
  row: T;
  index: number;
}

/**
 * Keeps the rows that have just left a list for a moment, so one can see what happened to them
 * instead of finding a different list. Render those with the class `leaving`.
 */
export function useLeaving<T extends { contract_id: number }>(rows: T[]): { row: T; leaving: boolean }[] {
  const [seen, setSeen] = useState<{ rows: T[]; gone: Leaving<T>[] }>({ rows, gone: [] });

  if (seen.rows !== rows) {
    const has = (row: T) => rows.some((r) => r.contract_id === row.contract_id);
    const left = seen.rows.map((row, index) => ({ row, index })).filter(({ row }) => !has(row));
    setSeen({ rows, gone: [...seen.gone.filter(({ row }) => !has(row)), ...left] });
  }

  const { gone } = seen;
  useEffect(() => {
    if (gone.length === 0) return;
    const timer = window.setTimeout(
      () => setSeen((prev) => (prev.gone === gone ? { ...prev, gone: [] } : prev)),
      motionMs(LEAVING_MS)
    );
    return () => window.clearTimeout(timer);
  }, [gone]);

  const all = rows.map((row) => ({ row, leaving: false }));
  for (const { row, index } of gone) all.splice(Math.min(index, all.length), 0, { row, leaving: true });
  return all;
}
