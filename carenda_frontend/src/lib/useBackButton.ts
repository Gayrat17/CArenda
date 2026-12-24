import { useEffect, useRef } from "react";

/** While the page is open, Telegram's own "back" calls `onBack` instead of closing the app. */
export function useBackButton(onBack: () => void): void {
  // In a ref, so that a new function on each render does not subscribe again
  const latest = useRef(onBack);
  useEffect(() => {
    latest.current = onBack;
  }, [onBack]);

  useEffect(() => {
    const button = window.Telegram?.WebApp?.BackButton;
    if (!button) return;
    const handleBack = () => {
      // An open window comes first: components/DialogA11y.tsx closes it
      if (!document.documentElement.dataset.dialogOpen) latest.current();
    };
    button.onClick(handleBack);
    button.show();
    return () => {
      button.offClick(handleBack);
      button.hide();
    };
  }, []);
}
