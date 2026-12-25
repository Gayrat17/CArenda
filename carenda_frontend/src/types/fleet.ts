export type UserPlan = "free" | "standard";
export type UserRole = "superadmin" | "arendator" | "owner" | "user" | "ijarachi";

/** When the bot reminds of payments: the arendator's choice, for all of their contracts. */
export interface ReminderSettings {
  /** A full hour by Tashkent time, 7 to 21. */
  hour: number;
  /** Days before the due date; 0: no reminder in advance. */
  days_before: 0 | 1 | 3 | 5 | 7;
  on_due_day: boolean;
  /** While a payment is late, a reminder every so many days; 0: none. */
  overdue_every: 0 | 1 | 3 | 7;
  /** The arendator's own list of today's and late payments, once a day. */
  daily_summary: boolean;
}

export interface User {
  id: number;
  telegram_id: number | null;
  username: string | null;
  full_name: string;
  phone: string;
  phone_number?: string;
  role: UserRole;
  invite_link?: string | null;
  is_registered?: boolean;
  is_onboarded?: boolean;
  is_superuser?: boolean;
  is_superadmin?: boolean;
  parent_owner?: number | null;
  parent_owner_name?: string | null;
  linked_arendator?: number | null;
  driver_id?: number | null;
  plan: UserPlan;
  cars_limit: number;
  cars_count: number;
  free_max_contracts?: number;
  expires_at: string;
  trial_ends_at?: string | null;
  subscription_expires_at?: string | null;
  is_frozen?: boolean;
  remaining_days?: number;
  is_subscription_active: boolean;
  can_add_car: boolean;
  default_annual_percent: string;
  /** Null for a renter; missing in an answer kept from before an update. */
  reminders?: ReminderSettings | null;
}

export interface CompleteOnboardingPayload {
  role: "arendator" | "ijarachi";
  phone_number: string;
  full_name?: string;
}

export interface ClientPaymentScheduleItem {
  id: number;
  month_number: number;
  due_date: string;
  expected_amount: string;
  paid_amount: string;
  remaining_amount: string;
  status: "pending" | "partial" | "overdue" | "paid" | "cancelled";
  paid_at: string | null;
  comment: string;
  days_overdue: number;
}

export interface ClientContract {
  id: number;
  invite_code?: string;
  is_active: boolean;
  car_name: string;
  car_year?: number | null;
  car_notes?: string;
  plate_number: string;
  owner_name: string;
  owner_phone: string;
  car_price: string;
  initial_payment: string;
  principal_amount: string;
  total_amount: string;
  monthly_amount: string;
  annual_percent: string;
  months_count: number;
  payment_day: number;
  start_date: string;
  /** Null while the contract is running. */
  closed_at: string | null;
  /** The day the car became the renter's own; null when it did not. */
  transferred_on: string | null;
  paid_total_usd: string;
  /** What is still owed: "0.00" for a closed contract. */
  remaining_total_usd: string;
  next_due_date: string | null;
  next_due_amount: string | null;
  payments: ClientPaymentScheduleItem[];
}

export interface ClientDashboardNextPayment {
  contract_id: number;
  car_name: string;
  car_year?: number | null;
  plate_number: string;
  owner_name?: string;
  owner_phone?: string;
  month_number: number;
  due_date: string;
  amount: string;
  days_left: number;
  is_overdue: boolean;
  is_today: boolean;
  days_overdue: number;
}

export interface ClientDashboardSummary {
  total_contracts: number;
  active_contracts: number;
  total_paid_usd: string;
  total_remaining_usd: string;
  next_payment: ClientDashboardNextPayment | null;
}

export interface ClientDashboardResponse {
  client: {
    id: number;
    full_name: string;
    phone: string;
    telegram_id: number | null;
    is_onboarded: boolean;
  };
  /** Names of the arendators this renter is connected to, with or without a contract. */
  connected_arendators: string[];
  contracts: ClientContract[];
  summary: ClientDashboardSummary;
}

export type UserScheduleContract = ClientContract;

export type MeResponse = User;

export interface BootstrapResponse {
  me: MeResponse;
  dashboard: DashboardResponse | null;
  cars: CarListItem[];
  user_schedule: UserScheduleContract[] | null;
}

export interface MeUpdateRequest {
  full_name?: string;
  phone?: string;
  default_annual_percent?: string | number;
  reminders?: Partial<ReminderSettings>;
}

/** "transferred": paid in full and now the renter's. Such a car is not in the list of cars. */
export type CarStatus = "available" | "rented" | "maintenance" | "transferred";

export interface ActiveContractSummary {
  contract_id: number;
  driver_name: string;
  driver_phone: string;
  driver_secondary_phone?: string;
  monthly_amount: string;
  next_due_date: string | null;
}

export interface Car {
  id: number;
  name: string;
  plate_number: string;
  default_price: string;
  year?: number | null;
  notes?: string;
  status: CarStatus;
  created_at: string;
}

export interface CarListItem extends Car {
  active_contract_summary: ActiveContractSummary | null;
}

export interface CarDetail extends Car {
  active_contract: Contract | null;
  past_contracts: ContractSummary[];
}

export interface CarUpdatePayload {
  name?: string;
  plate_number?: string;
  year?: number | null;
  notes?: string;
  default_price?: string | number;
  status?: CarStatus;
}

export interface Driver {
  id: number;
  full_name: string;
  phone: string;
  secondary_phone?: string;
  passport_info: string;
  notes: string;
  created_at: string;
  is_approved: boolean;
  telegram_linked: boolean;
  /** Running ones first, then the newest. */
  contracts: DriverContract[];
}

export interface DriverContract {
  id: number;
  is_active: boolean;
  /** The day the car became the renter's own; null when it did not. */
  transferred_on: string | null;
  car_id: number;
  car_name: string;
  plate_number: string;
}

/** A renter who asks to be connected again after being refused or unlinked. */
export interface TenantRequest {
  id: number;
  name: string;
  phone: string;
}

export interface DriverCreatePayload {
  full_name: string;
  phone: string;
  secondary_phone?: string;
  passport_info?: string;
  notes?: string;
}

export interface ContractSummary {
  id: number;
  invite_code?: string;
  car: number;
  car_name: string;
  plate_number: string;
  car_year?: number | null;
  car_notes?: string;
  driver: number;
  driver_id?: number;
  driver_telegram_linked?: boolean;
  driver_name: string;
  driver_phone: string;
  driver_secondary_phone?: string;
  car_price: string;
  initial_payment: string;
  annual_percent: string;
  months_count: number;
  payment_day: number;
  principal_amount: string;
  total_amount: string;
  monthly_amount: string;
  start_date: string;
  is_active: boolean;
  closed_at: string | null;
  close_note: string;
  /** The debt that closing cancelled: "0.00" when the contract was paid in full. */
  cancelled_amount: string;
  /** The day the car became the renter's own; null when it did not. */
  transferred_on: string | null;
  created_at: string;
}

export interface Contract extends ContractSummary {
  payments: Payment[];
  /**
   * Closed and paid in full, and the car has not been rented again: it can be marked as gone to
   * the renter (setCarTransferred). False once it is marked.
   */
  can_transfer_car: boolean;
  /** Newest first. */
  payment_history?: PaymentRecord[];
}

/** One sum received from the renter; it can cover several months. */
export interface PaymentRecord {
  id: number;
  received_at: string;
  amount: string;
  comment: string;
  months: { month_number: number; amount: string }[];
  /** "Bekor qilindi: <when>"; empty for a payment that counts. */
  cancel_note: string;
  /** Only the last payment entered by hand can be taken back. */
  can_cancel: boolean;
}

export type PaymentStatus = "pending" | "partial" | "overdue" | "paid" | "cancelled";

export interface Payment {
  id: number;
  contract: number;
  month_number: number;
  due_date: string;
  expected_amount: string;
  paid_amount: string;
  remaining_amount: string;
  status: PaymentStatus;
  paid_at: string | null;
  comment: string;
  is_postponed?: boolean;
  /** The day the renter promised to pay the debt. */
  promised_date?: string | null;
}

export interface OverduePaymentItem {
  id: number;
  contract_id: number;
  month_number?: number;
  car_name: string;
  plate_number: string;
  driver_name: string;
  driver_phone: string;
  due_date: string;
  expected_amount: string;
  paid_amount: string;
  remaining_amount: string;
  days_overdue: number;
  /** How many months of this contract are overdue (the row is the oldest one). */
  overdue_months?: number;
  /** Overdue debt of the whole contract; remaining_amount is the oldest month only. */
  overdue_total?: string;
  comment?: string;
  can_pay?: boolean;
  is_postponed?: boolean;
  /** All overdue months of the contract, oldest first. */
  installments?: OverdueInstallment[];
  comment_date?: string | null;
  reminded_today?: boolean;
  promised_date?: string | null;
  /** Days from today; negative when the promised date has passed. */
  promised_in_days?: number | null;
}

export interface OverdueInstallment {
  id: number;
  month_number: number;
  due_date: string;
  remaining_amount: string;
  days_overdue: number;
}

export interface UpcomingPaymentItem {
  id: number;
  contract_id: number;
  month_number?: number;
  car_name: string;
  plate_number: string;
  driver_name: string;
  driver_phone: string;
  due_date: string;
  expected_amount: string;
  paid_amount: string;
  remaining_amount: string;
  days_until_due: number;
  comment?: string;
  comment_date?: string | null;
  can_pay?: boolean;
  is_postponed?: boolean;
}

export interface DashboardResponse {
  total_cars: number;
  available_cars: number;
  rented_cars: number;
  maintenance_cars: number;
  active_contracts_count: number;
  completed_contracts_count?: number;
  total_contracts_count?: number;
  total_expected_usd: string;
  total_collected_usd: string;
  total_remaining_usd: string;
  // Optional: a cached copy from an older version has none of these.
  this_month_received_usd?: string;
  this_month_received_installments_usd?: string;
  this_month_received_initial_usd?: string;
  this_month_pending_usd?: string;
  this_month_pending_count?: number;
  can_create_contract?: boolean;
  create_contract_error?: string;
  overdue_count?: number;
  total_overdue_usd?: string;
  overdue_payments: OverduePaymentItem[];
  upcoming_count?: number;
  total_upcoming_usd?: string;
  upcoming_payments?: UpcomingPaymentItem[];
}

export interface MonthReportCar {
  car_id: number;
  car_name: string;
  plate_number: string;
  installments_usd: string;
  initial_usd: string;
  received_usd: string;
}

/** What was received in one month. Months are "YYYY-MM". */
export interface MonthReport {
  month: string;
  first_month: string;
  last_month: string;
  received_usd: string;
  received_installments_usd: string;
  received_initial_usd: string;
  cars: MonthReportCar[];
}

export interface ContractReminder {
  status: "ready" | "nothing_due" | "not_linked" | "sent_today";
  text: string;
  detail: string;
}

export interface InviteQr {
  invite_link: string;
  /** Data URI of the QR picture. */
  qr: string;
}

/** The sums and dates that a contract with the given terms will have. */
export interface CalculateResponse {
  principal_amount: string;
  total_amount: string;
  monthly_amount: string;
  annual_percent: string;
  first_due_date: string;
  last_due_date: string;
  /** The last month takes the rounding remainder. */
  last_amount: string;
  /** Months whose due date has already passed. */
  overdue_count: number;
}

/** What the payment schedule is made from. */
export interface ContractTermsPayload {
  car_price: number;
  initial_payment: number;
  annual_percent: number;
  months_count: number;
  payment_day: number;
  start_date: string;
}

export interface CreateContractPayload extends ContractTermsPayload {
  car_id?: number;
  car_name?: string;
  plate_number?: string;
  car_year?: number | null;
  car_notes?: string;
  driver_id: number;
}

export interface CloseContractPayload {
  close_note?: string;
  /** The car is the renter's now. Accepted only for a contract that is paid in full. */
  car_transferred?: boolean;
}

export interface RecordPaymentPayload {
  amount: string | number;
  comment?: string;
  /** Only when it was changed; null clears it. */
  promised_date?: string | null;
  /** The day the money came, when it is not today. */
  received_on?: string;
  /** Money that came in so'm; `amount` is what it makes at `exchange_rate`. */
  amount_uzs?: number;
  exchange_rate?: number;
}
