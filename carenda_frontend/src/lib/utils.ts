import type { BadgeTone } from "@/components/ui/Badge";
import type { Payment } from "@/types/fleet";

export function formatUSD(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "$0.00";
  const num = typeof value === "string" ? parseFloat(value) : value;
  if (isNaN(num)) return "$0.00";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num);
}

/**
 * Format percent as an integer string without decimals (e.g. 20 instead of 20.00).
 * Percent values in Carenda are always whole numbers.
 */
export function formatPercent(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "0";
  const num = typeof value === "string" ? parseFloat(value) : Number(value);
  if (isNaN(num)) return "0";
  return String(Math.round(num * 100) / 100);
}

/** A typed percent, "12,5" too: from 0 to 100 with at most two decimals. Null when it is not one. */
export function parsePercent(text: string): number | null {
  const clean = text.trim().replace(",", ".");
  if (!/^\d{1,3}(\.\d{1,2})?$/.test(clean) || Number(clean) > 100) return null;
  return Number(clean);
}

/**
 * A phone set to a language that writes 100,50 has a comma on the money keypad instead of a dot.
 * Dropping it would turn 100,5 into 1005, so a lone comma with up to two digits after it is the
 * decimal point; other commas separate thousands (1,000 or 1,000.50).
 */
function normalizeDecimal(value: string): string {
  return /^[^,.]*,\s*\d{0,2}\s*$/.test(value) ? value.replace(",", ".") : value.replace(/,/g, "");
}

/**
 * Formats a currency/amount input with thousands spaces (e.g. "10000" -> "10 000").
 * Preserves cents/decimals up to 2 decimal places if user enters them.
 */
export function formatMoneyInput(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "";
  const str = String(value).trim();
  if (!str) return "";

  // Strip all non-numeric characters except single decimal point
  const cleaned = normalizeDecimal(str).replace(/[^\d.]/g, "");
  if (!cleaned) return "";

  const parts = cleaned.split(".");
  // Strip leading zeros unless it's just "0"
  const integerPart = parts[0].replace(/^0+(?=\d)/, "");
  const formattedInt = integerPart.replace(/\B(?=(\d{3})+(?!\d))/g, " ");

  if (parts.length > 1) {
    const decimalPart = parts.slice(1).join("").slice(0, 2);
    return `${formattedInt || "0"}.${decimalPart}`;
  }

  return formattedInt;
}

/** A sum from the server for a field: "12000.00" -> "12 000". Empty when there is none. */
export function moneyField(value: string | number | null | undefined): string {
  const sum = Number(value) || 0;
  return sum > 0 ? formatMoneyInput(sum) : "";
}

/**
 * Parses a formatted money input string back into a plain floating-point number.
 */
export function parseMoneyValue(value: string | number | null | undefined): number {
  if (value === null || value === undefined || value === "") return 0;
  if (typeof value === "number") return isNaN(value) ? 0 : value;
  const clean = normalizeDecimal(String(value)).replace(/[^\d.]/g, "");
  const num = parseFloat(clean);
  return isNaN(num) ? 0 : num;
}

const toCents = (value: string | number) => Math.round(Number(value) * 100);

/** Adds up sums of money without the errors of binary fractions. */
export function sumMoney(values: (string | number)[]): number {
  return values.reduce<number>((sum, value) => sum + toCents(value), 0) / 100;
}

/**
 * The unpaid months of a contract, oldest first. Null when `paymentId` is not the oldest of them:
 * only that one can take money.
 */
export function openMonths(schedule: Payment[], paymentId: number): Payment[] | null {
  const open = schedule
    .filter((p) => p.status !== "paid" && p.status !== "cancelled")
    .sort((a, b) => a.month_number - b.month_number);
  return open[0]?.id === paymentId ? open : null;
}

/**
 * Spreads a payment over the unpaid months the way the server does (record_payment_service): the
 * oldest first, the rest over the following ones. Returns what each month gets.
 */
export function spreadPayment(amount: number, months: { remaining_amount: string }[]): number[] {
  let rest = toCents(amount);
  return months.map((month) => {
    const part = Math.min(rest, toCents(month.remaining_amount));
    rest -= part;
    return part / 100;
  });
}

/** Ref for a message that can appear out of sight, e.g. at the top of a long form. */
export function bringIntoView(element: HTMLElement | null): void {
  element?.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

export const UZBEK_OPERATOR_CODES = [
  "90", "91", "93", "94", "95", "97", "98", "99",
  "33", "50", "55", "71", "77", "78", "88",
] as const;

export const UZBEK_REGION_CODES: Record<string, string> = {
  "01": "Toshkent shahri",
  "10": "Toshkent viloyati",
  "20": "Sirdaryo viloyati",
  "25": "Jizzax viloyati",
  "30": "Samarqand viloyati",
  "40": "Farg'ona viloyati",
  "50": "Namangan viloyati",
  "60": "Andijon viloyati",
  "70": "Qashqadaryo viloyati",
  "75": "Surxondaryo viloyati",
  "80": "Buxoro viloyati",
  "85": "Navoiy viloyati",
  "90": "Xorazm viloyati",
  "95": "Qoraqalpog'iston R.",
};

const CYRILLIC_TO_LATIN_MAP: Record<string, string> = {
  А: "A", В: "B", С: "C", Е: "E", Н: "H", К: "K",
  М: "M", О: "O", Р: "P", Т: "T", Х: "X", У: "Y",
};

/**
 * Formats car license plate in Uzbekistan standard formats:
 * - Individual: 01 A 777 AA (2 digits region + 1 Latin letter + 3 digits + 2 Latin letters)
 * - Legal entity: 01 777 AAA (2 digits region + 3 digits + 3 Latin letters)
 * Auto-converts Cyrillic keyboard characters to uppercase Latin and strictly formats spacing.
 */
export function formatPlateNumber(value: string): string {
  if (!value) return "";
  let clean = value.toUpperCase();
  for (const [cyr, lat] of Object.entries(CYRILLIC_TO_LATIN_MAP)) {
    clean = clean.split(cyr).join(lat);
  }
  const raw = clean.replace(/[^A-Z0-9]/g, "");
  if (!raw) return "";

  // Plate must start with region code digits
  const startDigits = raw.replace(/^[^0-9]+/, "");
  if (!startDigits) return "";

  const region = startDigits.slice(0, 2);
  if (startDigits.length <= 2) return region;

  const rest = startDigits.slice(2);
  // Case A: 3rd character is a Latin letter (Individual: 01 A 777 AA)
  if (/^[A-Z]/.test(rest)) {
    const letter1 = rest[0];
    const afterLetter1 = rest.slice(1);
    const digitsPart = (afterLetter1.match(/^\d{1,3}/) || [""])[0];
    const afterDigits = afterLetter1.slice(digitsPart.length).replace(/[^A-Z]/g, "").slice(0, 2);

    let res = region + " " + letter1;
    if (digitsPart) res += " " + digitsPart;
    if (afterDigits) res += " " + afterDigits;
    return res;
  } else if (/^\d/.test(rest)) {
    // Case B: 3rd character is a digit (Legal entity: 01 777 AAA)
    const digitsPart = (rest.match(/^\d{1,3}/) || [""])[0];
    const afterDigits = rest.slice(digitsPart.length).replace(/[^A-Z]/g, "").slice(0, 3);

    let res = region + " " + digitsPart;
    if (afterDigits) res += " " + afterDigits;
    return res;
  }

  return region;
}

export interface UzbekPlateInfo {
  clean: string;
  region: string;
  hasRegion: boolean;
  isRegionValid: boolean;
  regionName: string | null;
  plateType: "individual" | "legal" | null;
  isComplete: boolean;
  isValid: boolean;
  error: string | null;
}

/**
 * Returns comprehensive region, type and validation metadata for Uzbekistan vehicle plate.
 */
export function getUzbekPlateInfo(plate: string | null | undefined): UzbekPlateInfo {
  if (!plate || !plate.trim()) {
    return {
      clean: "",
      region: "",
      hasRegion: false,
      isRegionValid: false,
      regionName: null,
      plateType: null,
      isComplete: false,
      isValid: false,
      error: null,
    };
  }

  const clean = plate.trim().toUpperCase();
  const raw = clean.replace(/[^A-Z0-9]/g, "");
  const region = raw.slice(0, 2);
  const hasRegion = region.length === 2 && /^\d{2}$/.test(region);
  const regionName = hasRegion ? (UZBEK_REGION_CODES[region] || null) : null;
  const isRegionValid = Boolean(regionName);

  const isIndividual = /^\d{2}\s?[A-Z]\s?\d{3}\s?[A-Z]{2}$/.test(clean);
  const isLegal = /^\d{2}\s?\d{3}\s?[A-Z]{3}$/.test(clean);

  const plateType: "individual" | "legal" | null = isIndividual
    ? "individual"
    : isLegal
    ? "legal"
    : /^\d{2}\s?[A-Z]/.test(clean)
    ? "individual"
    : /^\d{2}\s?\d/.test(clean)
    ? "legal"
    : null;

  const isComplete = isIndividual || isLegal;
  const isValid = isRegionValid && isComplete;

  let error: string | null = null;
  if (hasRegion && !isRegionValid) {
    error = "Mavjud bo'lmagan hudud kodi";
  } else if (raw.length > 2 && !isComplete) {
    error = "Format: 01 A 777 AA yoki 01 777 AAA";
  }

  return {
    clean,
    region,
    hasRegion,
    isRegionValid,
    regionName,
    plateType,
    isComplete,
    isValid,
    error,
  };
}

/**
 * Validates if the plate number matches Uzbekistan vehicle formats and has valid region code.
 */
export function isValidPlateNumber(plate: string | null | undefined): boolean {
  return getUzbekPlateInfo(plate).isValid;
}

/**
 * Formats Uzbekistan mobile phone number as: +998 (XX) XXX-XX-XX
 * Prefix +998 cannot be modified or deleted.
 * When allowEmpty is true, returns empty string if no digits are entered.
 */
export function formatUzbekPhone(value: string, allowEmpty = false): string {
  if (!value || !value.trim()) {
    return allowEmpty ? "" : "+998 ";
  }

  // Extract all numeric digits
  let digits = value.replace(/\D/g, "");

  // If input started with country code 998, strip it to extract 9 national digits
  if (digits.startsWith("998")) {
    digits = digits.slice(3);
  } else if (digits.startsWith("8") && digits.length === 10) {
    digits = digits.slice(1);
  }

  // Max 9 national digits (XX XXX XX XX)
  digits = digits.slice(0, 9);

  if (allowEmpty && digits.length === 0) {
    return "";
  }

  if (digits.length === 0) {
    return "+998 ";
  }

  if (digits.length <= 2) {
    return `+998 (${digits}`;
  }

  if (digits.length <= 5) {
    return `+998 (${digits.slice(0, 2)}) ${digits.slice(2)}`;
  }

  if (digits.length <= 7) {
    return `+998 (${digits.slice(0, 2)}) ${digits.slice(2, 5)}-${digits.slice(5)}`;
  }

  return `+998 (${digits.slice(0, 2)}) ${digits.slice(2, 5)}-${digits.slice(5, 7)}-${digits.slice(7, 9)}`;
}

/** A saved phone as people read it: +998 (90) 123-45-67. A foreign number stays as it was saved. */
export function showPhone(phone: string): string {
  return /^\+?998\d{9}$/.test(phone.replace(/[\s()-]/g, "")) ? formatUzbekPhone(phone) : phone;
}

export interface UzbekPhoneInfo {
  digits: string;
  operator: string;
  hasOperator: boolean;
  isValidOperator: boolean;
  isComplete: boolean;
  isValid: boolean;
  backendPhone: string;
  error: string | null;
}

/**
 * Validates Uzbekistan phone number for valid operator code and completeness.
 */
export function validateUzbekPhone(phone: string | null | undefined): UzbekPhoneInfo {
  let digits = (phone || "").replace(/\D/g, "");
  if (digits.startsWith("998")) {
    digits = digits.slice(3);
  } else if (digits.startsWith("8") && digits.length === 10) {
    digits = digits.slice(1);
  }
  digits = digits.slice(0, 9);

  const operator = digits.slice(0, 2);
  const hasOperator = digits.length >= 2;
  const isValidOperator = !hasOperator || (UZBEK_OPERATOR_CODES as readonly string[]).includes(operator);
  const isComplete = digits.length === 9;
  const isValid = isComplete && isValidOperator;
  const backendPhone = digits.length === 9 ? `+998${digits}` : "";

  let error: string | null = null;
  if (hasOperator && !isValidOperator) {
    error = "Noto'g'ri operator kodi kiritildi";
  } else if (!isComplete && digits.length > 0) {
    error = "Telefon raqami to'liq kiritilishi shart";
  }

  return {
    digits,
    operator,
    hasOperator,
    isValidOperator,
    isComplete,
    isValid,
    backendPhone,
    error,
  };
}

/**
 * Cleans phone number to standard backend format: +998XXXXXXXXX (no spaces or formatting characters).
 */
export function cleanPhoneForBackend(phone: string | null | undefined): string {
  if (!phone) return "";
  let digits = phone.replace(/\D/g, "");
  if (digits.startsWith("998")) {
    digits = digits.slice(3);
  } else if (digits.startsWith("8") && digits.length === 10) {
    digits = digits.slice(1);
  }
  digits = digits.slice(0, 9);
  return digits.length === 9 ? `+998${digits}` : "";
}

/**
 * Validates if the phone number contains valid operator code and complete 9 national digits.
 */
export function isValidUzbekPhone(phone: string | null | undefined): boolean {
  if (!phone) return false;
  return validateUzbekPhone(phone).isValid;
}

/**
 * Returns today's date formatted as YYYY-MM-DD in the user's local timezone
 * (avoids UTC timezone shift issues where toISOString returns yesterday's date).
 */
export function getLocalDateString(dateInput: Date = new Date()): string {
  const year = dateInput.getFullYear();
  const month = String(dateInput.getMonth() + 1).padStart(2, "0");
  const day = String(dateInput.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function formatDate(dateString: string | null | undefined): string {
  if (!dateString) return "—";
  try {
    // Accepts "YYYY-MM-DD", ISO "YYYY-MM-DDTHH:MM..." and "YYYY-MM-DD HH:MM..." (str(datetime))
    const clean = dateString.split(/[T ]/)[0];
    const parts = clean.split("-");
    if (parts.length === 3) {
      const [year, month, day] = parts;
      return `${day}.${month}.${year}`;
    }
    return dateString;
  } catch {
    return dateString;
  }
}

const MONTH_NAMES = [
  "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun",
  "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr",
];

/** "2026-12" -> "Dekabr 2026". */
export function formatMonth(month: string): string {
  const [year, number] = month.split("-");
  return `${MONTH_NAMES[Number(number) - 1]} ${year}`;
}

/** The month before (-1) or after (1) a "YYYY-MM". */
export function shiftMonth(month: string, step: number): string {
  const [year, number] = month.split("-").map(Number);
  const total = year * 12 + number - 1 + step;
  return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, "0")}`;
}

export function formatDateTime(dateTimeString: string | null | undefined): string {
  if (!dateTimeString) return "—";
  try {
    const date = new Date(dateTimeString);
    if (isNaN(date.getTime())) return dateTimeString;
    const day = String(date.getDate()).padStart(2, "0");
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const year = date.getFullYear();
    const hours = String(date.getHours()).padStart(2, "0");
    const mins = String(date.getMinutes()).padStart(2, "0");
    return `${day}.${month}.${year} ${hours}:${mins}`;
  } catch {
    return dateTimeString;
  }
}

/** The state of a car for the arendator: under contract (in time or not), free or in repair. */
export function getContractStatusInfo(
  hasActiveContract: boolean,
  isOverdue: boolean,
  inMaintenance = false
): { key: "active" | "overdue" | "free" | "maintenance"; label: string; tone: BadgeTone } {
  // A car without an active contract is free or in repair; closed *contracts* are listed separately.
  if (!hasActiveContract) {
    return inMaintenance
      ? { key: "maintenance", label: "Ta'mirda", tone: "warn" }
      : { key: "free", label: "Bo'sh", tone: "plain" };
  }
  return isOverdue
    ? { key: "overdue", label: "Muddati o'tgan", tone: "debt" }
    : { key: "active", label: "Faol", tone: "brand" };
}

const PAYMENT_STATUSES: Record<string, { label: string; tone: BadgeTone }> = {
  paid: { label: "To'langan", tone: "paid" },
  partial: { label: "Qisman", tone: "warn" },
  overdue: { label: "Muddati o'tgan", tone: "debt" },
  pending: { label: "Kutilmoqda", tone: "plain" },
  cancelled: { label: "Bekor qilingan", tone: "plain" },
};

export function getPaymentStatusInfo(status: string): { label: string; tone: BadgeTone } {
  return PAYMENT_STATUSES[status] ?? { label: status, tone: "plain" };
}

/**
 * Strips all formatting from phone number to create a valid RFC 3966 URI
 * (e.g. "+998 90 123 45 67" -> "+998901234567") without illegal spaces.
 */
export function cleanPhoneNumber(phone: string | null | undefined): string {
  if (!phone) return "";
  const cleaned = phone.trim().replace(/[^\d+]/g, "");
  if (cleaned.startsWith("998")) {
    return `+${cleaned}`;
  }
  return cleaned;
}

/**
 * Initiates a phone call natively across standard mobile browsers and Telegram Mini App WebViews.
 */
export function initiatePhoneCall(phone: string | null | undefined): void {
  const clean = cleanPhoneNumber(phone);
  if (!clean || typeof window === "undefined") return;

  const telUri = `tel:${clean}`;
  try {
    const a = document.createElement("a");
    a.href = telUri;
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      try {
        document.body.removeChild(a);
      } catch {
        // ignore cleanup error
      }
    }, 150);
  } catch {
    window.location.href = telUri;
  }
}

/**
 * Formats a so'm amount with space-grouped thousands ("150 000"). Unlike
 * toLocaleString("uz-UZ"), the output is identical in Node and every browser
 * (ICU data differs), so it is safe in server-rendered markup.
 */
export function formatSum(n: number | string): string {
  const value = Math.round(Number(n) || 0);
  return String(value).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
}
