<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->

## Look and shared parts

Every page is built from `src/components/ui/`; do not style a button, a card or a window by hand.

- **Colours** are names from `src/app/globals.css` (`bg-card`, `text-mute`, `bg-brand`, `text-debt`...), never raw Tailwind colours: each has a light and a dark value, and the look follows Telegram's theme (`src/lib/theme.ts`). Blue is the main action, red is debt and what cannot be undone, green is received money, amber is "soon". A quiet block is `rounded-control bg-soft`; add `on-soft` when it holds buttons, badges or fields.
- **Actions:** `Button` (one `main` per screen) with `useAction` (`src/lib/useAction.ts`): it blocks double taps, shows the spinner and the check mark, and keeps the error. Results go to `notify()`, errors of a window stay in the window as a `Notice`.
- **Windows:** `Sheet` or `ConfirmSheet`, each in its own `<Presence>` so that it can animate out. `DialogA11y` handles Telegram's back button, Escape and focus through `aria-modal` and `data-dialog-close`.
- **Fields:** `Field` with `Input`, `InputWithSign`, `Select`, `DateInput`; `Switch` for on/off, `Choices` for one of a few answers that each need a word of explanation. Money is typed through `formatMoneyInput` and read with `parseMoneyValue` (`moneyField` for a sum from the server), a percent with `parsePercent`. The terms of a contract are one component (`TermsFields`) for the form and for correcting.
- **Loading, failure, nothing yet:** `Loading` with `Skeleton`, `LoadError` (first load) or `StaleNotice` (old data stays), `EmptyState`.
- Text is in Uzbek, in sentence case, without emoji. One thing has one name: ijarachi, mashina, muddati o'tgan, Free. Smallest text is 13px, smallest button 36px. Check pages at 360px in both looks.
