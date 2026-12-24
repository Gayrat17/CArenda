"use client";

import React, { useState } from "react";
import { ApiError, decideTenantRequest } from "@/lib/api";
import { TenantRequest } from "@/types/fleet";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";
import { Notice } from "@/components/ui/Notice";
import { Presence } from "@/components/ui/Presence";
import { notify, notifyError } from "@/lib/notify";
import { useAction } from "@/lib/useAction";
import { showPhone } from "@/lib/utils";

/** Answered already or gone: there is nothing left to decide. */
const isOver = (err: unknown) => err instanceof ApiError && (err.status === 409 || err.status === 404);

const FALLBACK = "So'rovga javob berishda xatolik yuz berdi.";

function RequestCard({ request, onChanged, onReject }: RequestCardProps) {
  const { run, stateOf, error, setError } = useAction<"approve">();

  const handleApprove = () =>
    void run("approve", {
      request: () => decideTenantRequest(request.id, true),
      onDone: () => {
        notify("Ijarachi ulandi", "success", request.name);
        onChanged();
      },
      fallback: FALLBACK,
      onError: (err) => {
        if (!isOver(err)) {
          setError(err instanceof Error && err.message ? err.message : FALLBACK);
          return;
        }
        notifyError(err, FALLBACK);
        onChanged();
      },
    });

  return (
    <Card className="p-4">
      <p className="text-base font-semibold break-words capitalize">{request.name}</p>
      <p className="num text-sm text-mute">{showPhone(request.phone)}</p>
      <p className="mt-1.5 text-sm text-mute">Siz uni ilgari rad etgan yoki uzgansiz.</p>
      {error && (
        <Notice tone="debt" className="mt-3">
          {error}
        </Notice>
      )}
      <div className="mt-3 grid grid-cols-2 gap-2">
        <Button onClick={onReject}>Rad etish</Button>
        <Button look="main" state={stateOf("approve")} doneLabel="Ulandi" onClick={handleApprove}>
          Tasdiqlash
        </Button>
      </div>
    </Card>
  );
}

interface RequestCardProps {
  request: TenantRequest;
  /** Reloads the renters and the requests. */
  onChanged: () => void;
  onReject: () => void;
}

/** Renters who were refused or unlinked before and ask to be connected again. */
export function TenantRequests({ requests, onChanged }: { requests: TenantRequest[]; onChanged: () => void }) {
  const [rejecting, setRejecting] = useState<TenantRequest | null>(null);
  const { run, busy, error, setError } = useAction<"reject">();

  const handleReject = (request: TenantRequest) =>
    void run("reject", {
      request: () => decideTenantRequest(request.id, false),
      onDone: () => {
        setRejecting(null);
        notify("So'rov rad etildi", "success", request.name);
        onChanged();
      },
      fallback: FALLBACK,
      onError: (err) => {
        if (!isOver(err)) {
          setError(err instanceof Error && err.message ? err.message : FALLBACK);
          return;
        }
        setRejecting(null);
        notifyError(err, FALLBACK);
        onChanged();
      },
    });

  return (
    <>
      {requests.length > 0 && (
        <section className="mb-5">
          <h2 className="mb-2.5 px-0.5 font-semibold">Ulanishni so&apos;rayapti</h2>
          <div className="space-y-3">
            {requests.map((request) => (
              <RequestCard
                key={request.id}
                request={request}
                onChanged={onChanged}
                onReject={() => {
                  setError(null);
                  setRejecting(request);
                }}
              />
            ))}
          </div>
        </section>
      )}

      {/* Outside the section: a refresh may take the last request away while the window is open */}
      <Presence>
        {rejecting && (
          <ConfirmSheet
            look="danger"
            title="So'rov rad etilsinmi?"
            text="Ijarachiga botda xabar boradi. U taklif havolasini qayta ochib, yana so'rashi mumkin."
            confirmLabel="Rad etish"
            busy={busy}
            error={error}
            onConfirm={() => handleReject(rejecting)}
            onClose={() => setRejecting(null)}
          />
        )}
      </Presence>
    </>
  );
}
