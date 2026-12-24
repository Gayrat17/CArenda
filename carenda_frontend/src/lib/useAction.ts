import { useRef, useState } from "react";

/** How long "done" stays on the button before the window closes: enough to be noticed. */
const DONE_MS = 600;
/** By then a window is gone; a button that stays on its page is ready to be used again. */
const RESET_MS = 320;

const wait = (ms: number) => new Promise<void>((resolve) => window.setTimeout(resolve, ms));

interface ActionSteps<T> {
  request: () => Promise<T>;
  /** Called once "done" has been seen: close the window, reload the list. */
  onDone: (result: T) => void;
  /** What to say when the failure brings no text of its own. */
  fallback: string;
  /** For a failure that needs more than a message; `error` stays empty then. */
  onError?: (error: unknown) => void;
}

/**
 * One action at a time: busy while the request runs, "done" for a moment, then `onDone`.
 * `Kind` names the buttons that can start one, so that only the pressed button shows it.
 */
export function useAction<Kind extends string>() {
  const [running, setRunning] = useState<{ kind: Kind; state: "busy" | "done" } | null>(null);
  const [error, setError] = useState<string | null>(null);
  // State alone updates too late to stop the second tap of a double tap
  const locked = useRef(false);

  const run = async <T>(kind: Kind, { request, onDone, fallback, onError }: ActionSteps<T>) => {
    if (locked.current) return;
    locked.current = true;
    setError(null);
    setRunning({ kind, state: "busy" });
    const release = () => {
      locked.current = false;
      setRunning(null);
    };

    let result: T;
    try {
      result = await request();
    } catch (err) {
      release();
      if (onError) onError(err);
      else setError(err instanceof Error && err.message ? err.message : fallback);
      return;
    }
    setRunning({ kind, state: "done" });
    await wait(DONE_MS);
    onDone(result);
    await wait(RESET_MS);
    release();
  };

  return {
    run,
    error,
    setError,
    /** Some action is running: the rest of the window waits. */
    busy: running !== null,
    /** The state of the button that starts this action. */
    stateOf: (kind: Kind) => (running?.kind === kind ? running.state : undefined),
  };
}
