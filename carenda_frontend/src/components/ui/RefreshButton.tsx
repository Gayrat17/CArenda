"use client";

import React from "react";
import { RefreshCw } from "lucide-react";
import { IconButton } from "./Button";

/** The round button of a page header that loads the page again. */
export function RefreshButton({ busy, onClick }: { busy: boolean; onClick: () => void }) {
  return (
    <IconButton
      icon={RefreshCw}
      label="Yangilash"
      look="card"
      disabled={busy}
      onClick={onClick}
      className={busy ? "rounded-full [&>svg]:animate-spin" : "rounded-full"}
    />
  );
}
