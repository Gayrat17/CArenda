import { useEffect, useRef, useState } from "react";
import { notify } from "@/lib/notify";

/** Copies a text; `copied` stays true for a moment, for the button's check mark. */
export function useCopy(): { copied: boolean; copy: (text: string) => Promise<void> } {
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      notify("Nusxalab bo'lmadi. Matnni bosib turib nusxalang.", "error");
      return;
    }
    setCopied(true);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setCopied(false), 1800);
  };

  return { copied, copy };
}
