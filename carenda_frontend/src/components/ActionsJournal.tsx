"use client";

import React, { useCallback, useEffect, useState } from "react";
import { History } from "lucide-react";
import { getSuperadminActions } from "@/lib/api";
import { cx } from "@/lib/cx";
import { formatDateTime } from "@/lib/utils";
import { SuperadminAction } from "@/types/subscription";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { LoadError } from "@/components/ui/LoadError";
import { Notice } from "@/components/ui/Notice";
import { Sheet } from "@/components/ui/Sheet";
import { Loading, Skeleton } from "@/components/ui/Skeleton";

/** Given is green, taken away is red; the other titles stay as the text. */
const TITLE_COLOURS: Partial<Record<SuperadminAction["kind"], string>> = {
  request_approved: "text-paid",
  plan_granted: "text-paid",
  unfrozen: "text-paid",
  request_rejected: "text-debt-ink",
  frozen: "text-debt-ink",
  account_deleted: "text-debt-ink",
};

/** What the superadmins have done, newest first. */
export function ActionsJournal({ onClose }: { onClose: () => void }) {
  const [rows, setRows] = useState<SuperadminAction[] | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [retrying, setRetrying] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);

  const load = useCallback(
    () =>
      void getSuperadminActions()
        .then(({ actions, has_more }) => {
          setRows(actions);
          setHasMore(has_more);
          setLoadError(null);
        })
        .catch(setLoadError)
        .finally(() => setRetrying(false)),
    []
  );

  useEffect(load, [load]);

  const loadMore = (shown: SuperadminAction[]) => {
    setLoadingMore(true);
    setMoreError(null);
    void getSuperadminActions(shown[shown.length - 1].id)
      .then(({ actions, has_more }) => {
        setRows([...shown, ...actions.filter((action) => !shown.some((row) => row.id === action.id))]);
        setHasMore(has_more);
      })
      .catch((err) =>
        setMoreError(err instanceof Error && err.message ? err.message : "Yuklab bo'lmadi. Qayta urinib ko'ring.")
      )
      .finally(() => setLoadingMore(false));
  };

  return (
    <Sheet tall title="Amallar jurnali" onClose={onClose}>
      {!rows ? (
        loadError !== null ? (
          <LoadError
            error={loadError}
            onRetry={() => {
              setRetrying(true);
              load();
            }}
            busy={retrying}
          />
        ) : (
          <Loading>
            {[1, 2, 3, 4].map((row) => (
              <Skeleton key={row} className="h-20" small />
            ))}
          </Loading>
        )
      ) : rows.length === 0 ? (
        <EmptyState icon={History} title="Hali amal yo'q" text="Superadminlarning har bir amali shu yerga yoziladi." />
      ) : (
        <>
          <ul className="divide-y divide-line">
            {rows.map((row) => (
              <li key={row.id} className="py-3 leading-snug break-words first:pt-1">
                <p className={cx("text-[15px] font-bold", TITLE_COLOURS[row.kind])}>{row.title}</p>
                {row.target_name && <p className="mt-0.5 text-sm">{row.target_name}</p>}
                {row.details && <p className="mt-0.5 text-sm whitespace-pre-wrap">{row.details}</p>}
                <p className="mt-1 text-[13px] text-mute">
                  {row.actor_name} · {row.place} · <span className="num">{formatDateTime(row.created_at)}</span>
                </p>
              </li>
            ))}
          </ul>
          {hasMore && (
            <div className="space-y-2">
              {moreError && <Notice tone="debt">{moreError}</Notice>}
              <Button look="ghost" wide state={loadingMore ? "busy" : undefined} onClick={() => loadMore(rows)}>
                Yana ko&apos;rsatish
              </Button>
            </div>
          )}
        </>
      )}
    </Sheet>
  );
}
