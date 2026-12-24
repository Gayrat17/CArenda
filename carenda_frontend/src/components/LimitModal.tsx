"use client";

import React from "react";
import { useRouter } from "next/navigation";
import { ConfirmSheet } from "@/components/ui/ConfirmSheet";

interface LimitModalProps {
  title: string;
  reason: string;
  onClose: () => void;
  closeLabel: string;
  actionLabel?: string;
}

/** Why a new contract cannot be added, and the way to the plans. */
export function LimitModal({
  title,
  reason,
  onClose,
  closeLabel,
  actionLabel = "Tarifni oshirish",
}: LimitModalProps) {
  const router = useRouter();

  return (
    <ConfirmSheet
      title={title}
      text={reason}
      confirmLabel={actionLabel}
      cancelLabel={closeLabel}
      onConfirm={() => router.push("/subscription")}
      onClose={onClose}
    />
  );
}
