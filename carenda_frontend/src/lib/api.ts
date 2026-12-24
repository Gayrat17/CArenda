import { notify } from "@/lib/notify";
import {
  BootstrapResponse,
  CalculatePayload,
  CalculateResponse,
  CarCreatePayload,
  CarDetail,
  CarListItem,
  CarUpdatePayload,
  CloseContractPayload,
  Contract,
  ContractReminder,
  ContractSummary,
  CreateContractPayload,
  DashboardResponse,
  Driver,
  DriverCreatePayload,
  InviteQr,
  MeResponse,
  MeUpdateRequest,
  OverduePaymentItem,
  Payment,
  RecordPaymentPayload,
} from "@/types/fleet";

declare global {
  interface Window {
    Telegram?: {
      WebApp?: {
        initData?: string;
        initDataUnsafe?: {
          user?: {
            id?: number;
            first_name?: string;
            last_name?: string;
            username?: string;
            language_code?: string;
          };
          [key: string]: unknown;
        };
        close?: () => void;
        ready?: () => void;
        expand?: () => void;
        platform?: string;
        isFullscreen?: boolean;
        requestFullscreen?: () => void;
        openLink?: (url: string) => void;
        openTelegramLink?: (url: string) => void;
        shareMessage?: (messageId: string, callback?: (sent: boolean) => void) => void;
        isVersionAtLeast?: (version: string) => boolean;
        onEvent?: (event: string, handler: (data?: { error?: string }) => void) => void;
        offEvent?: (event: string, handler: (data?: { error?: string }) => void) => void;
        disableVerticalSwipes?: () => void;
        showAlert?: (message: string, callback?: () => void) => void;
        HapticFeedback?: {
          notificationOccurred?: (type: string) => void;
          impactOccurred?: (style: string) => void;
        };
        [key: string]: unknown;
      };
    };
  }
}

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "/api/v1";

interface CacheEntry<T> {
  data: T;
  timestamp: number;
}

const apiCache = new Map<string, CacheEntry<unknown>>();
const CACHE_TTL_MS = 30_000;
const STORAGE_PREFIX = "carenda_cache_";

export function getTelegramUserId(): string {
  if (typeof window === "undefined") return "dev";
  const tgUser = window.Telegram?.WebApp?.initDataUnsafe?.user;
  return tgUser?.id ? String(tgUser.id) : "dev";
}

export function clearApiCache(): void {
  apiCache.clear();
  if (typeof window !== "undefined") {
    try {
      const userId = getTelegramUserId();
      const prefix = `${STORAGE_PREFIX}${userId}`;
      for (let i = window.localStorage.length - 1; i >= 0; i--) {
        const key = window.localStorage.key(i);
        if (
          key &&
          key !== "carenda_onboarding_seen" &&
          (key.startsWith(prefix) ||
            key.startsWith("carenda_bootstrap_") ||
            key.startsWith("carenda_cache_") ||
            key.startsWith("carenda_"))
        ) {
          window.localStorage.removeItem(key);
        }
      }
    } catch {
      // Ignore localStorage errors
    }
  }
}

/**
 * Universal logout handler:
 * - Informs backend at /auth/logout/ to invalidate sessions and tenant cache
 * - Purges all local storage, session storage, memory cache, and cookies
 * - Sets carenda_logged_out marker so login page does not auto-redirect
 * - Executes hard replace to /login?logged_out=1
 */
export async function logout(): Promise<void> {
  try {
    await apiFetch("/auth/logout/", { method: "POST", forceRefresh: true });
  } catch (err) {
    console.warn("Backend logout request completed with note:", err);
  } finally {
    clearApiCache();
    if (typeof window !== "undefined") {
      try {
        const authKeys = [
          "access_token",
          "refresh_token",
          "token",
          "jwt",
          "user_role",
          "role",
          "user_data",
          "carenda_auth_token",
          "carenda_role",
          "carenda_user",
        ];
        authKeys.forEach((k) => {
          window.localStorage.removeItem(k);
          window.sessionStorage.removeItem(k);
        });

        for (let i = window.localStorage.length - 1; i >= 0; i--) {
          const key = window.localStorage.key(i);
          if (
            key &&
            key !== "carenda_onboarding_seen" &&
            (key.startsWith("carenda_") || key.startsWith("carenda-"))
          ) {
            window.localStorage.removeItem(key);
          }
        }
        for (let i = window.sessionStorage.length - 1; i >= 0; i--) {
          const key = window.sessionStorage.key(i);
          if (key && (key.startsWith("carenda_") || key.startsWith("carenda-"))) {
            window.sessionStorage.removeItem(key);
          }
        }

        window.sessionStorage.setItem("carenda_logged_out", "true");

        document.cookie.split(";").forEach((cookie) => {
          const eqPos = cookie.indexOf("=");
          const name = eqPos > -1 ? cookie.substring(0, eqPos).trim() : cookie.trim();
          if (name) {
            document.cookie = `${name}=;expires=Thu, 01 Jan 1970 00:00:00 GMT;path=/;`;
          }
        });
      } catch (e) {
        console.error("Storage cleanup failed:", e);
      }

      window.location.replace("/login?logged_out=1");
    }
  }
}

/**
 * Resets user onboarding and role state on backend and client,
 * safely allowing the user to select Arendator or Ijarachi anew.
 */
export async function switchRole(): Promise<void> {
  try {
    await apiFetch("/auth/switch-role/", { method: "POST", forceRefresh: true });
  } catch (err) {
    console.warn("Backend switch-role request note:", err);
  } finally {
    clearApiCache();
    if (typeof window !== "undefined") {
      try {
        window.localStorage.removeItem("user_role");
        window.localStorage.removeItem("role");
        window.sessionStorage.removeItem("user_role");
        window.sessionStorage.setItem("carenda_switch_role", "true");
        window.sessionStorage.setItem("carenda_logged_out", "true");
      } catch {
        // ignore
      }
      window.location.replace("/login?switch_role=1");
    }
  }
}


/**
 * Synchronously reads the cached Bootstrap payload from memory or localStorage.
 * Enables 0ms immediate UI hydration on frame 1 without waiting for React effects or network.
 */
export function getCachedBootstrapSync(): BootstrapResponse | null {
  if (typeof window === "undefined") return null;

  // 1. Check in-memory Map cache
  for (const [key, entry] of apiCache.entries()) {
    if (key.includes("/bootstrap/") || key.includes("/bootstrap")) {
      return entry.data as BootstrapResponse;
    }
  }

  // 2. Check persistent window.localStorage
  try {
    const userId = getTelegramUserId();
    const primaryKey = `${STORAGE_PREFIX}${userId}_/bootstrap/`;
    const fallbackKey = `${STORAGE_PREFIX}${userId}_/bootstrap`;
    const altKey = `carenda_bootstrap_${userId}`;

    const raw =
      window.localStorage.getItem(primaryKey) ||
      window.localStorage.getItem(fallbackKey) ||
      window.localStorage.getItem(altKey);

    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object") {
        if ("data" in parsed && parsed.data) {
          return parsed.data as BootstrapResponse;
        }
        if ("me" in parsed && parsed.me) {
          return parsed as BootstrapResponse;
        }
      }
    }
  } catch {
    // Ignore localStorage errors
  }
  return null;
}

export interface ApiFetchOptions extends RequestInit {
  forceRefresh?: boolean;
}

/** HTTP error from the backend; `status` lets callers branch on 401/403/404 instead of message text. */
export class ApiError extends Error {
  constructor(message: string, public readonly status: number, public readonly code?: string) {
    super(message);
    this.name = "ApiError";
  }
}

// DRF validation errors look like {"field": ["message", ...], "non_field_errors": [...]}:
// show the messages themselves, never the raw JSON.
function fieldErrorsText(data: unknown): string {
  const messages: string[] = [];
  const collect = (value: unknown) => {
    if (typeof value === "string") messages.push(value);
    else if (Array.isArray(value)) value.forEach(collect);
    else if (value && typeof value === "object") Object.values(value).forEach(collect);
  };
  collect(data);
  return messages.length ? Array.from(new Set(messages)).join(" ") : "So'rovda xatolik bor.";
}

export async function apiFetch<T>(
  endpoint: string,
  options: ApiFetchOptions = {}
): Promise<T> {
  const method = (options.method || "GET").toUpperCase();
  let cleanEndpoint = endpoint.startsWith("/") ? endpoint : `/${endpoint}`;
  if (!cleanEndpoint.endsWith("/") && !cleanEndpoint.includes("?") && !cleanEndpoint.includes(".")) {
    cleanEndpoint = `${cleanEndpoint}/`;
  }
  const url = `${API_BASE_URL}${cleanEndpoint}`;

  // Read Telegram initData from WebApp or URL hash fallback
  let initData = "";
  if (typeof window !== "undefined") {
    initData = window.Telegram?.WebApp?.initData?.trim() || "";
    if (!initData && window.location.hash.includes("tgWebAppData=")) {
      try {
        const hashParams = new URLSearchParams(window.location.hash.substring(1));
        initData = hashParams.get("tgWebAppData") || "";
      } catch {
        // ignore
      }
    }
  }

  // Safely encode non-ASCII characters (e.g. smart quotes, Cyrillic, Uzbek letters)
  // so Headers.set never throws WebKit 'TypeError: Load failed' or ByteString errors
  let safeInitData = initData;
  if (safeInitData && /[^\x00-\x7F]/.test(safeInitData)) {
    safeInitData = encodeURI(safeInitData);
  }
  const authHeaderValue = safeInitData ? `tma ${safeInitData}` : "tma dev";

  const cacheKey = `${authHeaderValue}:${cleanEndpoint}`;

  // Cache lookup for non-mutating GET requests (Memory -> localStorage)
  if (method === "GET" && !options.forceRefresh) {
    const memCached = apiCache.get(cacheKey);
    if (memCached && Date.now() - memCached.timestamp < CACHE_TTL_MS) {
      return memCached.data as T;
    }

    if (typeof window !== "undefined") {
      try {
        const userId = getTelegramUserId();
        const storageKey = `${STORAGE_PREFIX}${userId}_${cleanEndpoint}`;
        const raw = window.localStorage.getItem(storageKey);
        if (raw) {
          const entry = JSON.parse(raw);
          if (entry && Date.now() - entry.timestamp < CACHE_TTL_MS) {
            apiCache.set(cacheKey, entry);
            return entry.data as T;
          }
        }
      } catch {
        // Ignore localStorage errors
      }
    }
  }

  // forceRefresh is a cache flag for this wrapper, not a fetch() option
  const fetchOptions: RequestInit = { ...options };
  delete (fetchOptions as { forceRefresh?: boolean }).forceRefresh;

  const headers = new Headers(fetchOptions.headers || {});
  if (!headers.has("Content-Type") && !(fetchOptions.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  headers.set("Authorization", authHeaderValue);

  let response: Response;
  try {
    response = await fetch(url, {
      ...fetchOptions,
      headers,
    });
  } catch (netErr: unknown) {
    const errorMsg = netErr instanceof Error ? netErr.message : String(netErr);
    throw new Error(
      `Tarmoq xatoligi (API ga ulanib bo'lmadi: ${errorMsg}). Backend server ishlayotganligini tekshiring.`
    );
  }

  if (!response.ok) {
    let rawText = "";
    try {
      rawText = await response.text();
    } catch {
      rawText = "";
    }

    let errorBody = "";
    let errorCode: string | undefined;
    if (rawText) {
      try {
        const errorData = JSON.parse(rawText);
        if (typeof errorData?.code === "string") errorCode = errorData.code;
        errorBody =
          errorData.detail ||
          errorData.message ||
          (typeof errorData === "string" ? errorData : fieldErrorsText(errorData));
      } catch {
        errorBody = rawText;
      }
    }

    // A 503 with a code is the backend's own answer, not an unreachable server.
    if (response.status === 503 && errorCode) {
      throw new ApiError(errorBody, response.status, errorCode);
    }

    if (
      response.status === 502 ||
      response.status === 503 ||
      response.status === 504 ||
      errorBody.includes("ECONNREFUSED") ||
      errorBody.includes("Failed to proxy")
    ) {
      throw new Error(
        "Backend serverga ulanib bo'lmadi (127.0.0.1:8000). Iltimos, Django backend serverni ishga tushiring."
      );
    }

    throw new ApiError(errorBody || `HTTP error ${response.status}`, response.status, errorCode);
  }

  // Any mutation clears client-side cache immediately
  if (method !== "GET") {
    clearApiCache();
  }

  // Handle 204 No Content
  if (response.status === 204) {
    return {} as T;
  }

  const result = (await response.json()) as T;
  if (method === "GET") {
    const entry: CacheEntry<unknown> = { data: result, timestamp: Date.now() };
    apiCache.set(cacheKey, entry);
    if (typeof window !== "undefined") {
      try {
        const userId = getTelegramUserId();
        const storageKey = `${STORAGE_PREFIX}${userId}_${cleanEndpoint}`;
        window.localStorage.setItem(storageKey, JSON.stringify(entry));
        if (cleanEndpoint.startsWith("/bootstrap")) {
          window.localStorage.setItem(`carenda_bootstrap_${userId}`, JSON.stringify(result));
        }
      } catch {
        // Ignore localStorage storage quota errors
      }
    }
  }

  return result;
}

// Bootstrap (Single-request fast startup)
export async function getBootstrap(
  options?: { forceRefresh?: boolean }
): Promise<BootstrapResponse> {
  return apiFetch<BootstrapResponse>("/bootstrap/", options);
}

// User & Settings
export async function getMe(options?: { forceRefresh?: boolean }): Promise<MeResponse> {
  return apiFetch<MeResponse>("/me/", options);
}

export async function updateMe(payload: MeUpdateRequest): Promise<MeResponse> {
  return apiFetch<MeResponse>("/me/", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

/** Asks the bot to write the arendator's invitation; the ID goes to WebApp.shareMessage(). */
export async function prepareInvitation(): Promise<{ prepared_message_id: string }> {
  return apiFetch<{ prepared_message_id: string }>("/invite/share/", { method: "POST" });
}

export async function getInviteQr(): Promise<InviteQr> {
  return apiFetch<InviteQr>("/invite/qr/", { forceRefresh: true });
}

// Payment reminders to the renter
export async function getContractReminder(contractId: number): Promise<ContractReminder> {
  return apiFetch<ContractReminder>(`/contracts/${contractId}/reminder/`, { forceRefresh: true });
}

export async function sendContractReminder(
  contractId: number,
  text: string
): Promise<{ status: "sent"; detail: string }> {
  return apiFetch<{ status: "sent"; detail: string }>(`/contracts/${contractId}/reminder/`, {
    method: "POST",
    body: JSON.stringify({ text }),
  });
}

// Dashboard
export async function getDashboard(options?: { forceRefresh?: boolean }): Promise<DashboardResponse> {
  return apiFetch<DashboardResponse>("/dashboard/", options);
}

// Fleet / Cars
export async function getCars(options?: { forceRefresh?: boolean }): Promise<CarListItem[]> {
  return apiFetch<CarListItem[]>("/cars/", options);
}

export async function getCarDetail(
  carId: number,
  options?: { forceRefresh?: boolean }
): Promise<CarDetail> {
  return apiFetch<CarDetail>(`/cars/${carId}/`, options);
}

export async function createCar(payload: CarCreatePayload): Promise<CarDetail> {
  return apiFetch<CarDetail>("/cars/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateCar(
  carId: number,
  payload: CarUpdatePayload
): Promise<CarDetail> {
  return apiFetch<CarDetail>(`/cars/${carId}/`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

// Drivers
export async function getDrivers(options?: { forceRefresh?: boolean }): Promise<Driver[]> {
  return apiFetch<Driver[]>("/drivers/", options);
}

export async function createDriver(
  payload: DriverCreatePayload
): Promise<Driver> {
  return apiFetch<Driver>("/drivers/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateDriver(
  driverId: number,
  payload: Partial<DriverCreatePayload>
): Promise<Driver> {
  return apiFetch<Driver>(`/drivers/${driverId}/`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function unlinkDriverTelegram(
  driverId: number
): Promise<{ detail: string; driver_id: number }> {
  return apiFetch<{ detail: string; driver_id: number }>(
    `/drivers/${driverId}/unlink-telegram/`,
    { method: "POST", forceRefresh: true }
  );
}

// Contracts & Calculations
export async function calculateContractPreview(
  payload: CalculatePayload
): Promise<CalculateResponse> {
  return apiFetch<CalculateResponse>("/contracts/calculate/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function getContracts(
  isActive?: boolean,
  options?: { forceRefresh?: boolean }
): Promise<ContractSummary[]> {
  const query = isActive !== undefined ? `?is_active=${isActive}` : "";
  return apiFetch<ContractSummary[]>(`/contracts/${query}`, options);
}

export async function createContract(
  payload: CreateContractPayload
): Promise<Contract> {
  return apiFetch<Contract>("/contracts/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function closeContract(
  contractId: number,
  payload?: CloseContractPayload
): Promise<ContractSummary> {
  return apiFetch<ContractSummary>(`/contracts/${contractId}/close/`, {
    method: "POST",
    body: JSON.stringify(payload || {}),
  });
}

// Payments
export async function getOverduePayments(): Promise<OverduePaymentItem[]> {
  return apiFetch<OverduePaymentItem[]>("/payments/overdue/");
}

export async function recordPayment(
  paymentId: number,
  payload: RecordPaymentPayload
): Promise<Payment> {
  const result = await apiFetch<Payment>(`/payments/${paymentId}/pay/`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
  clearApiCache();
  return result;
}

/** Saves the promised date alone, without money. */
export async function setPromisedDate(paymentId: number, date: string | null): Promise<void> {
  await apiFetch(`/payments/${paymentId}/promise/`, {
    method: "PATCH",
    body: JSON.stringify({ promised_date: date }),
  });
}

export async function postponePayment(
  paymentId: number,
  comment?: string
): Promise<{ detail: string; payments: Payment[] }> {
  const result = await apiFetch<{ detail: string; payments: Payment[] }>(
    `/payments/${paymentId}/postpone/`,
    {
      method: "POST",
      body: JSON.stringify({ comment }),
    }
  );
  clearApiCache();
  return result;
}

// Excel Export
export async function downloadExcelReport(): Promise<void> {
  let initData = "";
  if (typeof window !== "undefined") {
    initData = window.Telegram?.WebApp?.initData?.trim() || "";
  }
  const isTelegram = Boolean(initData);
  const cleanEndpoint = `/export/excel/${isTelegram ? "?send_to_bot=1" : ""}`;
  const url = `${API_BASE_URL}${cleanEndpoint}`;

  const authHeaderValue = initData ? `tma ${initData}` : "tma dev";

  const response = await fetch(url, {
    headers: {
      Authorization: authHeaderValue,
    },
  });

  if (!response.ok) {
    throw new Error("Excel hisobotini yuklab olishda xatolik yuz berdi.");
  }

  // Inside Telegram WebApp, mobile WebViews block blob downloads and trigger broken "open link" popups.
  // Instead, the file is delivered directly to the user's Telegram chat by the bot.
  if (isTelegram) {
    notify(
      "✅ Umumiy park Excel (.xlsx) hisoboti Telegram botingizga yuborildi!\n\nBot chatidan faylni ko'rishingiz yoki yuklab olishingiz mumkin.",
      "success"
    );
    return;
  }

  const blob = await response.blob();
  const downloadUrl = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = downloadUrl;
  a.download = "carenda_hisobot.xlsx";
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.URL.revokeObjectURL(downloadUrl);
}

export async function downloadSingleContractExcel(
  contractId: number,
  filename?: string
): Promise<void> {
  let initData = "";
  if (typeof window !== "undefined") {
    initData = window.Telegram?.WebApp?.initData?.trim() || "";
  }
  const isTelegram = Boolean(initData);
  const cleanEndpoint = `/contracts/${contractId}/export/excel/${isTelegram ? "?send_to_bot=1" : ""}`;
  const url = `${API_BASE_URL}${cleanEndpoint}`;

  const authHeaderValue = initData ? `tma ${initData}` : "tma dev";

  const response = await fetch(url, {
    headers: {
      Authorization: authHeaderValue,
    },
  });

  if (!response.ok) {
    throw new Error("Shartnoma Excel hisobotini yuklab olishda xatolik yuz berdi.");
  }

  // Inside Telegram WebApp, mobile WebViews block blob downloads and trigger broken "open link" popups.
  // Instead, the file is delivered directly to the user's Telegram chat by the bot.
  if (isTelegram) {
    notify(
      "✅ Shartnoma Excel (.xlsx) hisoboti Telegram botingizga yuborildi!\n\nBot chatidan faylni ko'rishingiz yoki yuklab olishingiz mumkin.",
      "success"
    );
    return;
  }

  const blob = await response.blob();
  const downloadUrl = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = downloadUrl;
  a.download = filename || `shartnoma_${contractId}.xlsx`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.URL.revokeObjectURL(downloadUrl);
}

// User (Driver) Schedule API
export async function getUserSchedule(options?: { forceRefresh?: boolean }): Promise<import("@/types/fleet").UserScheduleContract[]> {
  return apiFetch<import("@/types/fleet").UserScheduleContract[]>("/my-schedule/", options);
}

export const getClientContracts = getUserSchedule;

export async function getClientDashboard(options?: { forceRefresh?: boolean }): Promise<import("@/types/fleet").ClientDashboardResponse> {
  return apiFetch<import("@/types/fleet").ClientDashboardResponse>("/client/dashboard/", options);
}

export async function downloadClientContractExcel(
  contractId: number,
  filename?: string
): Promise<void> {
  let initData = "";
  if (typeof window !== "undefined") {
    initData = window.Telegram?.WebApp?.initData?.trim() || "";
  }
  const isTelegram = Boolean(initData);
  const cleanEndpoint = `/client/contracts/${contractId}/export/excel/${isTelegram ? "?send_to_bot=1" : ""}`;
  const url = `${API_BASE_URL}${cleanEndpoint}`;

  const authHeaderValue = initData ? `tma ${initData}` : "tma dev";

  const response = await fetch(url, {
    headers: {
      Authorization: authHeaderValue,
    },
  });

  if (!response.ok) {
    throw new Error("Shartnoma Excel hisobotini yuklab olishda xatolik yuz berdi.");
  }

  if (isTelegram) {
    notify(
      "✅ Shartnoma to'lov jadvali Excel (.xlsx) formati Telegram botingizga yuborildi!\n\nBot chatidan faylni ko'rishingiz yoki yuklab olishingiz mumkin.",
      "success"
    );
    return;
  }

  const blob = await response.blob();
  const downloadUrl = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = downloadUrl;
  a.download = filename || `shartnoma_${contractId}.xlsx`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.URL.revokeObjectURL(downloadUrl);
}

// Subscription & Payment Settings APIs
export async function getSubscriptionSettings(options?: { forceRefresh?: boolean }): Promise<import("@/types/subscription").SubscriptionSettings> {
  return apiFetch<import("@/types/subscription").SubscriptionSettings>("/subscriptions/settings/", options);
}

export async function getPaymentSettings(options?: { forceRefresh?: boolean }): Promise<import("@/types/subscription").PaymentSettings> {
  return apiFetch<import("@/types/subscription").PaymentSettings>("/subscriptions/payment-settings/", options);
}

export async function updatePaymentSettings(
  data: FormData | Record<string, unknown>
): Promise<import("@/types/subscription").PaymentSettings> {
  const isFormData = data instanceof FormData;
  const result = await apiFetch<import("@/types/subscription").PaymentSettings>("/subscriptions/payment-settings/", {
    method: "PATCH",
    body: isFormData ? data : JSON.stringify(data),
  });
  clearApiCache();
  return result;
}

export async function createSubscriptionRequest(payload: {
  plan_type?: "standard";
  amount?: number;
  note?: string;
}): Promise<import("@/types/subscription").SubscriptionRequest> {
  const result = await apiFetch<import("@/types/subscription").SubscriptionRequest>("/subscriptions/request/", {
    method: "POST",
    body: JSON.stringify({
      plan_type: payload.plan_type || "standard",
      ...payload,
    }),
  });
  clearApiCache();
  return result;
}

export async function getMySubscriptionStatus(options?: { forceRefresh?: boolean }): Promise<import("@/types/subscription").SubscriptionStatusResponse> {
  return apiFetch<import("@/types/subscription").SubscriptionStatusResponse>("/subscriptions/status/", options);
}

export const getSubscriptionStatus = getMySubscriptionStatus;

// Auth & Onboarding APIs
export async function completeOnboarding(
  payload: import("@/types/fleet").CompleteOnboardingPayload
): Promise<import("@/types/fleet").MeResponse> {
  const result = await apiFetch<import("@/types/fleet").MeResponse>("/auth/complete-onboarding/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  clearApiCache();
  return result;
}

// Superadmin APIs
export async function getSuperadminArendators(params?: {
  search?: string;
  filter?: string;
  forceRefresh?: boolean;
}): Promise<import("@/types/subscription").SuperadminArendatorsResponse> {
  const qs = new URLSearchParams();
  if (params?.search) qs.set("search", params.search);
  if (params?.filter && params.filter !== "all") qs.set("filter", params.filter);
  const query = qs.toString();
  const endpoint = query ? `/superadmin/arendators/?${query}` : "/superadmin/arendators/";
  return apiFetch<import("@/types/subscription").SuperadminArendatorsResponse>(endpoint, {
    forceRefresh: params?.forceRefresh ?? true,
  });
}

export async function toggleArendatorFreeze(
  id: number
): Promise<{ detail: string; arendator: import("@/types/subscription").SuperadminArendatorItem }> {
  return apiFetch<{ detail: string; arendator: import("@/types/subscription").SuperadminArendatorItem }>(
    `/superadmin/arendators/${id}/toggle-freeze/`,
    {
      method: "POST",
      body: JSON.stringify({}),
    }
  );
}

export async function toggleArendatorMonitoring(
  id: number
): Promise<{ detail: string; arendator: import("@/types/subscription").SuperadminArendatorItem }> {
  return apiFetch<{ detail: string; arendator: import("@/types/subscription").SuperadminArendatorItem }>(
    `/superadmin/arendators/${id}/toggle-monitoring/`,
    {
      method: "POST",
      body: JSON.stringify({}),
    }
  );
}

export async function grantArendatorSubscription(
  id: number,
  days = 30
): Promise<{ detail: string; arendator: import("@/types/subscription").SuperadminArendatorItem }> {
  return apiFetch<{ detail: string; arendator: import("@/types/subscription").SuperadminArendatorItem }>(
    `/superadmin/arendators/${id}/grant-subscription/`,
    {
      method: "POST",
      body: JSON.stringify({ days }),
    }
  );
}

export async function getSuperadminSettings(): Promise<import("@/types/subscription").SubscriptionSettings> {
  return apiFetch<import("@/types/subscription").SubscriptionSettings>("/superadmin/settings/", {
    forceRefresh: true,
  });
}

export async function updateSuperadminSettings(
  payload: FormData | Record<string, unknown>
): Promise<import("@/types/subscription").SubscriptionSettings> {
  const isFormData = typeof FormData !== "undefined" && payload instanceof FormData;
  return apiFetch<import("@/types/subscription").SubscriptionSettings>("/superadmin/settings/", {
    method: "PATCH",
    body: isFormData ? payload : JSON.stringify(payload),
  });
}

export async function getSuperadminRequests(
  statusFilter: "pending" | "approved" | "rejected" | "all" = "pending"
): Promise<import("@/types/subscription").SubscriptionRequest[]> {
  return apiFetch<import("@/types/subscription").SubscriptionRequest[]>(
    `/superadmin/requests/?status=${statusFilter}`,
    { forceRefresh: true }
  );
}

export async function approveSuperadminRequest(
  id: number
): Promise<{ detail: string; request: import("@/types/subscription").SubscriptionRequest }> {
  return apiFetch<{ detail: string; request: import("@/types/subscription").SubscriptionRequest }>(
    `/superadmin/requests/${id}/approve/`,
    { method: "POST", body: JSON.stringify({}) }
  );
}

export async function rejectSuperadminRequest(
  id: number,
  reason = ""
): Promise<{ detail: string; request: import("@/types/subscription").SubscriptionRequest }> {
  return apiFetch<{ detail: string; request: import("@/types/subscription").SubscriptionRequest }>(
    `/superadmin/requests/${id}/reject/`,
    { method: "POST", body: JSON.stringify({ reason }) }
  );
}

export async function triggerNotifications(): Promise<{ detail: string }> {
  return apiFetch<{ detail: string }>("/superadmin/trigger-notifications/", {
    method: "POST",
    forceRefresh: true,
  });
}


