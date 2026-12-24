"use client";

import React from "react";
import { Button } from "./Button";
import { Notice } from "./Notice";
import { Sheet } from "./Sheet";

interface ConfirmSheetProps {
  title: string;
  /** What will happen, in one or two sentences. */
  text?: React.ReactNode;
  confirmLabel: string;
  cancelLabel?: string;
  /** danger: it cannot be undone. */
  look?: "main" | "danger";
  busy?: boolean;
  /** Why the action failed. The window stays open, so it can be tried again. */
  error?: string | null;
  confirmDisabled?: boolean;
  onConfirm: () => void;
  onClose: () => void;
  /** Extra fields, e.g. the reason of a refusal. */
  children?: React.ReactNode;
}

/** Asks before an action that is hard to undo. */
export function ConfirmSheet({
  title,
  text,
  confirmLabel,
  cancelLabel = "Bekor qilish",
  look = "main",
  busy = false,
  error,
  confirmDisabled = false,
  onConfirm,
  onClose,
  children,
}: ConfirmSheetProps) {
  return (
    <Sheet
      title={title}
      busy={busy}
      onClose={onClose}
      footer={
        <div className="grid grid-cols-2 gap-2">
          <Button size="l" disabled={busy} onClick={onClose}>
            {cancelLabel}
          </Button>
          <Button size="l" look={look} state={busy ? "busy" : undefined} disabled={confirmDisabled} onClick={onConfirm}>
            {confirmLabel}
          </Button>
        </div>
      }
    >
      <div className="space-y-3">
        {text && <div className="text-[15px] leading-relaxed text-mute">{text}</div>}
        {children}
        {error && <Notice tone="debt">{error}</Notice>}
      </div>
    </Sheet>
  );
}
