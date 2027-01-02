import axios from 'axios'
import { revokeAndSignOut, refreshAccessToken, tokenStore } from './auth'
import { useSession } from './store'
import type { ReminderMode } from './lending'

// Vite proxies /api -> the local worthWise backend (see vite.config.ts).
export const api = axios.create({ baseURL: '/api/v1' })

api.interceptors.request.use((config) => {
  const accessToken = tokenStore.getAccessToken()
  if (accessToken) {
    config.headers.set('Authorization', `Bearer ${accessToken}`)
  }
  // reading another organization as its nominee (read-only); the server checks the access is open
  const viewing = useSession.getState().viewingAs
  if (viewing && !config.url?.startsWith('/nominations')) config.headers.set('X-Nominee-For', viewing.orgId)
  return config
})

// On a 401, try exactly one silent refresh + retry before giving up and signing out —
// avoids booting the user to the login screen just because the 15-min access token expired.
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const { config, response } = error
    // nominee access was closed while the page was open: back to their own books
    if (response?.status === 403 && response?.data?.detail === 'no nominee access to this organization') {
      useSession.getState().exitNomineeView()
    }
    if (response?.status !== 401 || config._retried) {
      return Promise.reject(error)
    }
    config._retried = true

    const refreshed = await refreshAccessToken()

    if (!refreshed) {
      void revokeAndSignOut()
      return Promise.reject(error)
    }
    return api(config)
  },
)

// ── Types ────────────────────────────────────────────────────────────────────
export interface Me {
  id: string
  email: string | null
  display_name: string | null
  default_household_id: string | null
  phone?: string | null
  /** IANA zone alerts use (9 am there); empty until saved */
  time_zone?: string | null
  /** Zakat Manager switched on (Profile > Optional features); off by default */
  zakat_enabled?: boolean
}
/** Features each person switches on for themselves. */
export interface OptionalFeatures {
  zakat_manager: boolean
}
export type ZakatRuleSet = 'hanafi' | 'maliki' | 'shafii' | 'hanbali' | 'custom'
export type ZakatCalendar = 'umm_al_qura' | 'tabular'
/** Your own Zakat settings in this organization, with the next anniversary worked out. */
export interface ZakatSettings {
  rule_set: ZakatRuleSet | null
  calendar: ZakatCalendar
  day_offset: number
  anniversary_month: number | null
  anniversary_day: number | null
  currency: string | null
  /** the next time the Hijri anniversary falls; shortened = day 30 in a 29-day month this year */
  anniversary: { hijri: string; gregorian: string; shortened: boolean; approximate: boolean } | null
  today_hijri: string
}
export type ZakatSettingsUpdate = Partial<Pick<ZakatSettings, 'rule_set' | 'calendar' | 'day_offset' | 'anniversary_month' | 'anniversary_day' | 'currency'>>
export interface HijriYear {
  year: number
  month_lengths: number[]
  month_names: string[]
}
export type ZakatTarget = { holding_id: string } | { account_id: string } | { lending_id: string }
/** Your private Zakat details on one asset (nobody else sees this). Numbers arrive as strings. */
export interface ZakatCard {
  id: string
  target: { type: 'holding' | 'account' | 'lending'; id: string; name: string }
  metal: 'gold' | 'silver' | null
  usage: string | null
  detail: string | null
  form: 'jewellery' | 'investment' | 'utensil' | null
  share_pct: string
  weight_g: string | null
  purity: '24K' | '22K' | '21K' | '18K' | 'other' | null
  purity_fraction: string | null
  weight_allowance_pct: string
  treatment_override: 'include' | 'exclude' | null
  not_mine: boolean
  confirmed_at: string | null
  note: string | null
  updated_at: string
}
export type ZakatCardSave = ZakatTarget & {
  metal?: 'gold' | 'silver' | null
  usage?: string | null
  detail?: string | null
  form?: 'jewellery' | 'investment' | 'utensil' | null
  share_pct?: number | string
  weight_g?: number | string | null
  purity?: '24K' | '22K' | '21K' | '18K' | 'other' | null
  purity_fraction?: number | string | null
  weight_allowance_pct?: number | string
  treatment_override?: 'include' | 'exclude' | null
  not_mine?: boolean
  note?: string | null
}
/** Your own notification settings (the same in every organization). */
export interface NotificationSettings {
  whatsapp_number: string | null
  whatsapp_opt_in: boolean
  todo_alert_email: boolean
  todo_alert_whatsapp: boolean
  subscription_alert_email: boolean
  subscription_alert_whatsapp: boolean
  /** WhatsApp sending is switched on for CountPanda */
  whatsapp_available: boolean
  /** the same alerts in the bell */
  todo_alert_inapp: boolean
  subscription_alert_inapp: boolean
  /** offers from CountPanda in the bell (service notices always show) */
  promo_messages: boolean
}
export type NotificationSettingsUpdate = Partial<Omit<NotificationSettings, 'whatsapp_available'>>
/** One message in the bell: an in-app alert (this organisation) or an announcement from CountPanda. */
export interface InboxItem {
  id: string
  source: 'alert' | 'announcement'
  /** 'service' | 'promo' for announcements; the alert kind (e.g. 'todo_due') for alerts */
  kind: string
  title: string
  body: string
  /** an app path ('/todos') for alerts; an https://countpanda.com address for announcements */
  link_url: string | null
  link_label: string | null
  at: string
  read: boolean
  /** a service notice showing right now: listed first */
  pinned: boolean
}
export interface InboxPage { items: InboxItem[]; next: string | null }
export type InboxReadBody = { items: { source: InboxItem['source']; id: string }[] } | { all: true }
export type AccessLevel = 'none' | 'viewer' | 'editor' | 'manager'
export interface MemberProjectAccess {
  project_id: string
  access_level: AccessLevel
  can_view_shadow: boolean | null
}
export interface Member {
  sub: string
  email: string | null
  display_name: string | null
  org_role: string | null
  is_active: boolean
  has_signed_in: boolean
  can_view_shadow: boolean
  project_access: MemberProjectAccess[]
  manage_url: string
}
export interface MemberAccessUpdate {
  can_view_shadow?: boolean | null
  project_access?: { project_id: string; access_level: AccessLevel; can_view_shadow?: boolean | null }[]
}
export interface Account {
  id: string
  household_id: string
  code: string
  name: string
  type: string
  subtype: string | null
  parent_account_id: string | null
  normal_balance: string
  currency: string | null
  is_active: boolean
  is_heading: boolean
  system_locked: boolean
  /** An account the app itself posts to; `currency_exchange` takes no entries by hand. */
  system_key?: string | null
  opening_balance: string
  /** In `balance_currency`; null when mixed currencies can't be converted. */
  current_balance: string | null
  balance_currency: string | null
  balance_approx: boolean
  balance_mixed: boolean
  is_cash: boolean
  details?: AccountDetails | null
  /** A card's statement password is saved (the value never reaches the browser). */
  has_statement_password?: boolean
  /** The card's statement layout (own or shared); missing from the layouts list means withdrawn */
  statement_layout_id?: string | null
}
export interface AccountDetails {
  kind?: 'bank' | 'card' | 'wallet' | 'cash' | null
  bank_name?: string | null
  masked_number?: string | null
  ifsc?: string | null
  statement_day?: number | null
  due_day?: number | null
  credit_limit?: string | null
  min_due_percent?: string | null
}
export interface AccountCreatePayload {
  details?: Record<string, string | number> | null
  is_cash?: boolean
  code?: string | null
  name: string
  type?: string
  subtype?: string | null
  parent_account_id?: string | null
  /** instead of a parent: a standard heading the server finds */
  under?: 'loans' | 'loan_interest'
  normal_balance?: string
  currency?: string | null
  opening_balance?: number
  opening_as_of?: string | null
  opening_project_id?: string | null
}
export interface AccountUpdatePayload {
  details?: Record<string, string | number> | null
  is_cash?: boolean
  name?: string
  subtype?: string | null
  parent_account_id?: string | null
  currency?: string | null
  is_active?: boolean
  opening_balance?: number
  opening_as_of?: string | null
  opening_project_id?: string | null
}
export interface NextCodeParams {
  parent_account_id?: string
  type?: string
}
export interface LedgerParams {
  date_from?: string
  date_to?: string
  project_id?: string[]
  include_children?: boolean
  limit?: number
  offset?: number
}
export interface LedgerEntry {
  transaction_id: string
  date: string
  project_id: string
  description: string | null
  payee_name: string | null
  reference_no: string | null
  account_id: string
  account_name: string
  other_accounts: string
  debit: string
  credit: string
  balance: string | null
  currency: string
  is_reversal: boolean
  is_replacement: boolean
  is_opening: boolean
  restricted: boolean
}
export interface LedgerResponse {
  account: Account
  opening_balance: string | null
  closing_balance: string | null
  total_debit: string | null
  total_credit: string | null
  currency: string | null
  mixed_currencies: boolean
  total_entries: number
  entries: LedgerEntry[]
}
export interface Project {
  id: string
  name: string
  description?: string | null
  color?: string | null
  base_currency?: string | null
  is_archived?: boolean
  sort_order?: number
  full_amounts?: boolean
  /** Whether you can add to this project (editor or above); only projects you can add to can share a to-do folder. */
  can_write?: boolean
}
export interface ProjectPayload {
  name?: string
  description?: string | null
  color?: string | null
  base_currency?: string | null
  is_archived?: boolean
}
export interface TxnLine {
  id: string
  account_id: string
  direction: 'debit' | 'credit'
  amount: string
  primary_amount: string
  shadow_amount: string | null
  restricted: boolean
  memo: string | null
}
export interface Transaction {
  id: string
  date: string
  description: string | null
  currency: string
  status: 'draft' | 'posted' | 'void'
  project_id: string
  notes: string | null
  reference_no: string | null
  counterparty?: string | null
  payee_id: string | null
  payee_name: string | null
  replaces_id: string | null
  replaced_by_id: string | null
  /** The posted reversal of this entry, if any (it must be voided before this one can change). */
  reversed_by_id: string | null
  reversal_of_id: string | null
  voided_at: string | null
  void_reason: string | null
  is_opening: boolean
  /** The recurring entry this was made from. */
  recurring_entry_id?: string | null
  /** Half of a transfer between currencies. */
  is_transfer?: boolean
  /** The other half; null when its project is not open to this person. */
  transfer_other_id?: string | null
  /** Whether this person may void, reverse or correct it: that takes rights on both projects. */
  transfer_can_change?: boolean
  /** Received or paid in advance: the month ("YYYY-MM") its income or spending belongs to. */
  advance_month?: string | null
  /** The clearing entry the app posted on the 1st of that month. */
  advance_entry_id?: string | null
  /** Parallel to lines: the income or spending account each advance line stands for. */
  advance_source_accounts?: (string | null)[]
  /** A clearing entry: the advance it came from, and that entry's date. */
  advance_of_id?: string | null
  advance_of_date?: string | null
  attachment_name: string | null
  has_attachment: boolean
  lines: TxnLine[]
}
export interface TxnLineInput {
  account_id: string
  direction: 'debit' | 'credit'
  amount: number | string
  split_mode?: 'none' | 'percent' | 'absolute'
  split_percent?: number
  split_primary?: number | string
  memo?: string | null
}
export interface CurrencyTransferSide {
  project_id: string
  account_id: string
  currency: string
  amount: string
}
export interface CurrencyTransferBody {
  date: string
  description: string | null
  notes: string | null
  reference_no: string | null
  payee_id: string | null
  sent: CurrencyTransferSide
  arrived: CurrencyTransferSide
  /** On top of the amount sent, in the sending currency. */
  fee: string
}
export interface CurrencyTransfer {
  sent: Transaction
  arrived: Transaction
}
export interface TxnBody {
  project_id: string
  date: string
  currency: string
  description?: string | null
  notes?: string | null
  payee_id?: string | null
  reference_no?: string | null
  status: 'draft' | 'posted'
  lines: TxnLineInput[]
  /** Any day of the month the entry is in advance for; null for none. */
  advance_month?: string | null
}
export interface TxnFilters {
  q?: string
  date_from?: string
  date_to?: string
  account_id?: string
  project_id?: string
  status?: string
  amount_min?: string
  amount_max?: string
  limit?: number
  offset?: number
}
export interface TxnHistoryEntry {
  action: string
  actor_sub: string | null
  created_at: string
  details: Record<string, unknown> | null
}
export interface TemplateLine {
  account_id: string
  direction: 'debit' | 'credit'
  amount?: string | null
  memo?: string | null
}
export interface Template {
  id: string
  name: string
  project_id: string | null
  description: string | null
  payee_id: string | null
  lines: TemplateLine[]
}
export interface TemplatePayload {
  name: string
  project_id?: string | null
  description?: string | null
  payee_id?: string | null
  lines: TemplateLine[]
}
export type RecurringKind = 'general' | 'subscription' | 'bill' | 'salary' | 'rent'
export interface RecurringPayload {
  name: string
  project_id: string
  currency: string
  description?: string | null
  notes?: string | null
  payee_id?: string | null
  lines: TemplateLine[]
  mode: 'post' | 'draft'
  kind?: RecurringKind
  frequency: 'daily' | 'weekly' | 'monthly' | 'yearly'
  interval: number
  start_date: string
  end_date?: string | null
  max_count?: number | null
  /** a subscription's "Assigned to"; left out: unchanged, null: nobody */
  assignee_id?: string | null
}
export interface RecurringEntry extends Omit<RecurringPayload, 'end_date' | 'max_count' | 'assignee_id'> {
  id: string
  end_date: string | null
  max_count: number | null
  next_index: number
  active: boolean
  next_due: string | null
  last_due: string | null
  generated_count: number
  last_run_at: string | null
  last_error: string | null
  upcoming: string[]
  status: 'active' | 'paused' | 'finished' | 'attention'
  assignee_id: string | null
  assignee_name: string | null
  /** false once the assignee can no longer see the subscription */
  assignee_has_access: boolean
}
export type RecurringUpdate = Partial<RecurringPayload> & { active?: boolean }
export interface RunResult {
  created: number
  drafted: number
  failed: number
}
export interface Reconciliation {
  id: string
  account_id: string
  currency: string
  statement_date: string
  statement_balance: string
  completed_at: string | null
  cleared_balance: string
  difference: string
  balanced: boolean
}
export interface ReconLine {
  line_id: string
  transaction_id: string
  date: string
  description: string | null
  reference_no: string | null
  /** Positive raises the account's own balance. */
  amount: string
  cleared: boolean
}
export interface ReconciliationState {
  account_id: string
  currency: string | null
  open: Reconciliation | null
  last_completed: Reconciliation | null
  lines: ReconLine[]
  history: Reconciliation[]
}
export interface LoanInput {
  name: string
  lender?: string | null
  project_id: string
  currency: string
  principal: string
  annual_rate: string
  tenure_months: number
  first_due: string
  emi?: string | null
  loan_account_id: string
  interest_account_id: string
  pay_account_id: string
  disbursed_on?: string | null
}
export interface LoanSummary {
  id: string
  name: string
  lender: string | null
  project_id: string
  currency: string
  principal: string
  annual_rate: string
  tenure_months: number
  first_due: string
  emi: string
  loan_account_id: string
  interest_account_id: string
  pay_account_id: string
  active: boolean
  outstanding: string
  paid_installments: number
  remaining_installments: number
  next_due: string | null
  total_interest_left: string
}
export interface LoanInstallment {
  id: string
  number: number
  due_date: string
  principal: string
  interest: string
  total: string
  balance_after: string
  status: 'scheduled' | 'posted' | 'skipped'
  transaction_id: string | null
  last_error: string | null
}
export interface LoanDetail extends LoanSummary {
  installments: LoanInstallment[]
}
export interface ActivityRow {
  id: string
  at: string
  actor: string
  action: string
  transaction_id: string | null
  details: Record<string, unknown> | null
}
export type HoldingKind = 'stock' | 'mutual_fund' | 'bond' | 'crypto' | 'fixed_deposit' | 'recurring_deposit' | 'retirement' | 'gold' | 'property' | 'vehicle' | 'other'
export interface Holding {
  id: string
  name: string
  kind: HoldingKind
  project_id: string
  account_id: string
  currency: string
  symbol: string | null
  notes: string | null
  units: string
  cost: string
  price: string | null
  price_date: string | null
  market_value: string | null
  unrealised: string | null
  realised: string
  income: string
  xirr: number | null
  estimated: boolean
  depreciation_rate: string | null
  nominee_name: string | null
  price_source: PriceSource | null
  deposit: DepositRead | null
}
export type PriceSource = 'amfi' | 'coingecko'
export type DepositCompounding = 'monthly' | 'quarterly' | 'half_yearly' | 'yearly'
export type DepositInterestMode = 'kept' | 'paid_monthly' | 'paid_quarterly'
export interface DepositIn {
  deposit_ref?: string | null
  start_date: string
  maturity_date: string
  rate: string
  compounding?: DepositCompounding
  interest_mode?: DepositInterestMode
  /** the FD's principal, or the RD's first instalment; for a running deposit, today's balance */
  amount: string
  instalment?: string | null
  pay_account_id?: string | null
  /** a deposit already under way: `amount` is today's balance */
  running?: boolean
}
export interface DepositTermsUpdate {
  deposit_ref?: string | null
  rate?: string
  maturity_date?: string
  compounding?: DepositCompounding
  interest_mode?: DepositInterestMode
  instalment?: string | null
  pay_account_id?: string | null
}
export interface DepositEvent {
  id: string
  kind: 'instalment' | 'interest' | 'maturity'
  due_date: string
  expected: string
  status: 'waiting' | 'confirmed' | 'skipped'
  amount: string | null
  tds: string | null
  transaction_id: string | null
  last_error: string | null
  /** waiting and past its due date */
  overdue: boolean
}
export interface DepositRead {
  deposit_ref: string | null
  start_date: string | null
  maturity_date: string | null
  schedule_from: string | null
  rate: string | null
  compounding: DepositCompounding | null
  interest_mode: DepositInterestMode | null
  instalment: string | null
  pay_account_id: string | null
  book_balance: string
  principal: string
  closed_on: string | null
  renewed_from_id: string | null
  next_event: DepositEvent | null
  /** waiting interest or maturity events that are due today or earlier */
  waiting_to_confirm: number
}
export interface DepositUpcoming {
  holding_id: string
  holding_name: string
  event_id: string
  kind: 'instalment' | 'interest' | 'maturity'
  due_date: string
  expected: string
  currency: string
  overdue: boolean
  last_error: string | null
}
export interface DepositConfirm {
  on?: string | null
  amount: string
  tds?: string
  pay_account_id?: string | null
  renew?: string
  /** the renewed deposit; its amount, start date and pay account are ignored by the server */
  new_terms?: DepositIn | null
}
export interface DepositClose extends DepositConfirm { on: string }
export interface RevaluationReport {
  currency: string
  date_to: string
  rows: { account_id: string; code: string; name: string; type: 'asset' | 'liability'; currency: string; balance: string; booked: string | null; rate: string | null; worth_now: string | null; gain: string | null }[]
  gain_on_assets: string
  gain_on_liabilities: string
  total_gain: string
  missing_rates: MissingRate[]
}
export interface HoldingSettings {
  notes?: string | null
  symbol?: string | null
  depreciation_rate?: string | null
  nominee_name?: string | null
  price_source?: PriceSource | null
  /** the terms of a deposit; on update only the fields sent change */
  deposit?: DepositTermsUpdate | null
}
export interface HoldingDocument { id: string; name: string; content_type: string; size: number; created_at: string }
export interface PortfolioHistory {
  currency: string
  benchmark_rate: string
  points: { on: string; value: string; cost: string; benchmark: string; all_priced: boolean }[]
  missing_rates: string[]
}
export type LendingEntryKind = 'lend' | 'repay' | 'write_off'
export interface Lending {
  id: string
  person: string
  project_id: string
  account_id: string
  currency: string
  lent_on: string
  due_on: string | null
  interest_rate: string | null
  notes: string | null
  lent: string
  repaid: string
  written_off: string
  interest_received: string
  outstanding: string
  closed: boolean
  overdue: boolean
  last_activity: string
  contact_phone: string | null
  contact_email: string | null
  reminder_mode: ReminderMode
  stopped: boolean
  stopped_on: string | null
  whatsapp_agreed: boolean
  whatsapp_available: boolean
  /** the next automatic email, only while automatic reminders can run */
  next_reminder_on: string | null
}
export interface LendingReminder {
  id: string
  channel: 'email' | 'whatsapp'
  how: 'auto' | 'manual'
  stage: 'before' | 'due' | 'overdue'
  overdue_number: number | null
  status: 'sent' | 'failed' | 'prepared'
  created_at: string
}
export interface LendingDetail extends Lending {
  entries: { id: string; on: string; kind: LendingEntryKind; principal: string; interest: string; note: string | null; transaction_id: string | null }[]
  documents: HoldingDocument[]
  /** newest first, the last 50 */
  reminders: LendingReminder[]
}
type LendingContacts = { contact_phone?: string | null; contact_email?: string | null; reminder_mode?: ReminderMode }
/** One reminder level as the organisation set it (level 0 is the heads-up, which never repeats). */
export interface DebtLevel {
  number: number
  /** level 0: days before the due date; levels 1 to 3: days late */
  start_days: number
  every_days: number | null
  max_count: number | null
  subject: string
  body: string
  is_default_wording: boolean
}
export interface DebtSettings { heads_up: boolean; saved: boolean; levels: DebtLevel[] }
/** a null subject or body means CountPanda's own wording */
export interface DebtLevelIn { start_days: number; every_days: number | null; max_count: number | null; subject: string | null; body: string | null }
export interface DebtSettingsIn { heads_up: boolean; levels: DebtLevelIn[] }
export interface DebtPreview { subject: string; body: string; your_name: string }
export interface DebtHistoryItem { at: string; level: number | null; label: string; channel: string; status: string }
/** The reminder setup of one receivable account (a loan's account included). */
export interface DebtorSetup {
  account_id: string
  is_loan: boolean
  name: string
  email: string | null
  phone: string | null
  whatsapp_agreed: boolean
  enabled: boolean
  term_days: number
  owed_since: string | null
  hold: boolean
  raised_level: number | null
  paused_until: string | null
  /** null with `owed` when the account's entries are in more than one currency (then `why` says so) */
  level: number | null
  why: string
  next_on: string | null
  ended: boolean
  stopped: boolean
  owed: string | null
  currency: string | null
  history: DebtHistoryItem[]
}
export interface DebtorSetupIn {
  name: string
  email: string | null
  phone: string | null
  enabled: boolean
  term_days: number
  owed_since: string | null
  hold: boolean
  raised_level: number | null
  paused_until: string | null
}
export interface HoldingTrade {
  id: string
  on: string
  kind: 'buy' | 'sell' | 'dividend' | 'bonus'
  units: string
  amount: string
  note: string | null
  transaction_id: string | null
  gain: string | null
}
export interface HoldingDetail extends Holding {
  trades: HoldingTrade[]
  prices: { id: string; as_of: string; price: string; source: string | null }[]
  documents: HoldingDocument[]
  events: DepositEvent[]
}
export interface Portfolio {
  currency: string
  as_of: string
  value: string
  cost: string
  unrealised: string
  realised: string
  income: string
  xirr: number | null
  allocation: { kind: string; value: string; percent: number }[]
  unpriced: string[]
  missing_rates: string[]
}
export interface GainRow {
  holding: string
  kind: string
  sold: string
  units: string
  proceeds: string
  cost: string
  gain: string
  days_held: number
  term: 'short' | 'long'
  currency: string
}
export interface GainsReport {
  date_from: string | null
  date_to: string
  long_term_days: number
  rows: GainRow[]
  short_total: string
  long_total: string
}
export interface Goal {
  id: string
  name: string
  target_amount: string
  currency: string
  target_date: string | null
  account_id: string | null
  notes: string | null
}
export interface NewLine {
  account_id: string
  direction: 'debit' | 'credit'
  amount: number
  split_mode?: 'none' | 'percent' | 'absolute'
  split_primary?: number
  memo?: string
}

export interface Instrument {
  id: string
  household_id: string
  project_id: string | null
  name: string
  kind: string
  provider: string | null
  status: string
  currency: string
  amount: string
  start_date: string | null
  end_date: string | null
  details: Record<string, unknown>
}

export interface InstrumentCreatePayload {
  project_id: string | null
  name: string
  kind: string
  provider: string | null
  status: string
  currency: string
  amount: number
  start_date: string | null
  end_date: string | null
  details: Record<string, unknown>
}

export interface Budget {
  id: string
  household_id: string
  project_id: string | null
  name: string
  kind: string
  currency: string
  period: string
  limit_amount: string
  notes: string | null
  carry_forward: boolean
  spent: string | null
  is_over_budget: boolean
  missing_rates: MissingRate[]
}

export interface BudgetCreatePayload {
  project_id: string | null
  name: string
  kind: string
  currency?: string
  period: string
  limit_amount: number
  notes: string | null
  carry_forward?: boolean
}

/** The monthly plan (Budget screen). Amounts are decimal strings; null means there is no figure. */
export type PlanState = 'saved' | 'estimate' | 'actual_only'
export interface PlanRow {
  account_id: string
  kind: 'income' | 'expense'
  original: string | null
  projected: string | null
  source: 'yours' | 'recurring' | 'average' | 'none'
  edited: boolean
  actual: string
  difference: string | null
  archived: boolean
}
export interface PlanFigures { original: string | null; projected: string | null; actual: string; difference: string | null }
export interface PlanLimit { budget_id: string; amount: string; carry_forward: boolean; spent: string | null }
export interface PlanView {
  project_id: string
  period: string
  currency: string
  state: PlanState
  rows: PlanRow[]
  totals: { income: PlanFigures; spending: PlanFigures }
  net: { original: string | null; projected: string | null; actual: string }
  limit: PlanLimit | null
  missing_rates: MissingRate[]
  planning_since: string | null
}
export interface PlanFigureUpdate { period: string; amount: number; this_month_only: boolean }
export interface OrgFigures { original: string | null; projected: string | null; actual: string }
export interface OrgPlanProject {
  project_id: string
  name: string
  currency: string
  state: PlanState
  income: OrgFigures | null
  spending: OrgFigures | null
  missing_rates: MissingRate[]
}
export interface OrgPlanView {
  period: string
  currency: string
  projects: OrgPlanProject[]
  totals: { income: OrgFigures; spending: OrgFigures }
  limits: { budget_id: string; name: string; amount: string; carry_forward: boolean; spent: string | null }[]
}
export interface CashFlowMonth {
  month: string
  kind: 'past' | 'current' | 'future'
  starts_with: string
  actual_in: string | null
  actual_out: string | null
  projected_in: string | null
  projected_out: string | null
  loan_principal: string | null
  ends_with_actual: string | null
  ends_with_projected: string | null
}
export interface CashFlowView { currency: string; project_id: string | null; months: CashFlowMonth[]; missing_rates: MissingRate[] }

/** Global search: one group per kind, always all kinds, in a fixed order. */
export type SearchKind = 'transactions' | 'loans' | 'lendings' | 'recurring' | 'holdings' | 'accounts' | 'payees' | 'todos'
export interface SearchHit {
  kind: SearchKind | string
  id: string
  title: string
  subtitle: string
  project_name: string | null
  date: string | null
  amount: string | null
  currency: string | null
  status: string | null
  folder_id: string | null
}
export interface SearchGroup { kind: SearchKind | string; hits: SearchHit[]; more: boolean }
export interface SearchResponse {
  groups: SearchGroup[]
  /** how the server read the query: its words and the ±10% amount range, if an amount was typed */
  words: string[]
  amount_min: string | null
  amount_max: string | null
}

export interface Payee {
  id: string
  household_id: string
  name: string
  rule_id: string | null
}

export interface RuleCondition {
  field: string
  op: string
  value: unknown
}
export interface RuleAction {
  field: string
  value: unknown
}
export interface Rule {
  id: string
  household_id: string
  stage: 'pre' | 'default' | 'post'
  conditions: RuleCondition[]
  actions: RuleAction[]
  is_active: boolean
}
export interface RuleCreatePayload {
  stage: 'pre' | 'default' | 'post'
  conditions: RuleCondition[]
  actions: RuleAction[]
  is_active?: boolean
}

export interface MissingRate {
  from_currency: string
  to_currency: string
  on_date: string
}
export type ReportName =
  | 'trial-balance'
  | 'profit-loss'
  | 'balance-sheet'
  | 'cash-flow-statement'
  | 'net-worth'
  | 'analysis'
export interface ReportColumn {
  key: string
  label: string
  kind: string
  currency: string | null
  date_from: string | null
  date_to: string | null
  project_id: string | null
  part: 'primary' | 'secondary' | 'total' | null
  group: string | null
}
export interface DrillRef {
  account_id: string | null
  include_descendants: boolean
  account_type: string | null
  date_from: string | null
  date_to: string
  basis: 'movement' | 'closing' | 'surplus' | 'fx_diff'
  cash_only: boolean
  side: 'in' | 'out' | null
  payee_key: string | null
  project_id: string | null
  txn_currency: string | null
}
export interface ReportRow {
  key: string
  label: string
  kind: 'account' | 'direct' | 'total' | 'computed' | 'surplus' | 'fx_diff'
  section: string
  depth: number
  account_id: string | null
  has_children: boolean
  percent?: boolean
  values: (string | null)[]
  drill: (DrillRef | null)[]
}
export interface ReportMeta {
  report: string
  currency: string | null
  currency_view: string
  restricted: boolean
  complete: boolean
  missing_rates: MissingRate[]
}
export interface ReportData extends ReportMeta {
  columns: ReportColumn[]
  rows: ReportRow[]
  balanced: boolean | null
  /** Net worth only. */
  series?: {
    key: string
    label: string
    currency: string | null
    points: { date: string; assets: string; liabilities: string; net_worth: string }[]
  }[]
  /** Spending and income analysis only. */
  shares?: Record<string, string>
  monthly?: { month: string; column: string; amount: string }[]
}
export interface ReportEntry {
  transaction_id: string
  date: string
  project_id: string
  project_name: string
  description: string | null
  payee: string | null
  account_id: string
  account_name: string
  other_accounts: string
  currency: string
  primary: string
  secondary: string
  amount: string
  converted_primary: string | null
  converted_secondary: string | null
  converted: string | null
}
export interface EntriesData extends ReportMeta {
  entries: ReportEntry[]
  subtotals: { currency: string; primary: string; secondary: string; amount: string }[]
  total_primary: string | null
  total_secondary: string | null
  total: string | null
  total_entries: number
}
export interface FxDifferenceData extends ReportMeta {
  rows: { currency: string; balance: string; at_movement: string; at_closing: string; difference: string }[]
  total: string | null
}
export interface Currency {
  code: string
  name: string
  symbol: string | null
  decimals: number
}
export interface ExchangeRate {
  id: string
  base_currency: string
  quote_currency: string
  rate: string
  as_of_date: string
  source: string
  is_global: boolean
}
export interface OrgSettings {
  name: string
  base_currency: string | null
  fiscal_year_start_month: number | null
  report_currency: string | null
}

export interface ImportPreviewRow {
  row_number: number
  date: string
  amount: string
  payee_name: string
  notes: string | null
  account_id: string | null
  /** The bank's own id for the line, when the file has one. */
  reference_no?: string | null
  /** Already in the books: same bank id, or same date, side and amount. */
  duplicate?: boolean
}
export interface ImportPreviewResponse {
  project_id: string
  source_account_id: string
  currency: string
  format?: 'csv' | 'ofx' | 'qif' | 'pdf'
  rows: ImportPreviewRow[]
  /** PDF statements: dated lines that could not be read */
  unread_lines?: string[]
  /** PDF statements: the lines with an amount that are not transactions (the summary box); never stored */
  other_lines?: OtherLine[]
  /** The statement's own totals checked against the rows read, with the card's or the chosen layout */
  totals?: StatementTotalsResult | null
  /** Layouts whose labels are all on this statement, when no layout was used */
  suggested_layouts?: { id: string; name: string; bank: string }[]
}
export type LayoutFigure = 'total_due' | 'previous_balance' | 'credits' | 'charges' | 'minimum_due'
export interface LayoutAnchor { label: string; where: 'same_line' | 'below'; index: number }
export interface StatementLayout {
  id: string
  name: string
  bank: string
  status: 'private' | 'offered' | 'shared' | 'declined' | 'withdrawn'
  /** Taught by this organisation (otherwise shared with everyone) */
  own: boolean
  anchors: Partial<Record<LayoutFigure, LayoutAnchor>>
  admin_note: string | null
}
export interface AdminStatementLayout {
  id: string
  name: string
  bank: string
  status: StatementLayout['status']
  anchors: Partial<Record<LayoutFigure, LayoutAnchor>>
  org_name: string | null
  offered_at: string | null
  admin_note: string | null
}
export interface StatementLayoutIn {
  name: string
  bank: string
  anchors: Partial<Record<LayoutFigure, LayoutAnchor>>
}
export interface LinePiece { x0: number; x1: number; text: string }
export interface OtherLine { text: string; pieces: LinePiece[]; above?: OtherLine | null }
export interface TotalsCheck { name: 'charges' | 'credits' | 'balance'; statement: string; read: string; difference: string; ok: boolean }
export interface StatementTotalsResult {
  layout_id: string
  layout_name: string | null
  /** The card's shared layout was withdrawn: choose another */
  withdrawn: boolean
  figures: Partial<Record<LayoutFigure, string | null>>
  checks: TotalsCheck[]
}
export interface ImportConfirmRow {
  date: string
  amount: number
  payee_name: string
  notes?: string | null
  reference_no?: string | null
  account_id: string
}

export interface Vault {
  id: string
  household_id: string
  project_id: string | null
  name: string
  kind: string
  value: string
  details: Record<string, unknown>
  notes: string | null
}

export interface VaultCreatePayload {
  project_id: string | null
  name: string
  kind: string
  value: string
  details: Record<string, unknown>
  notes: string | null
}

// ── Endpoints ────────────────────────────────────────────────────────────────
export interface TodoFolder {
  id: string
  name: string
  project_id: string | null
  project_name: string | null
  mine: boolean
  can_add: boolean
  can_manage: boolean
  open_count: number
  is_default: boolean
}

export interface Todo {
  id: string
  folder_id: string
  title: string
  notes: string | null
  due_on: string | null
  due_is_month: boolean
  assignee_id: string | null
  assignee_label: string | null
  done_at: string | null
  created_by: string
  created_at: string
  mine: boolean
}

export interface TodoInput {
  title?: string
  folder_id?: string
  due_on?: string | null
  due_is_month?: boolean
  notes?: string | null
  assignee_id?: string | null
  done?: boolean
}

export const wwApi = {
  search: (q: string) => api.get<SearchResponse>('/search', { params: { q } }).then((r) => r.data),
  todoFolders: () => api.get<TodoFolder[]>('/todo-folders').then((r) => r.data),
  addTodoFolder: (body: { name: string; project_id?: string | null }) => api.post<TodoFolder>('/todo-folders', body).then((r) => r.data),
  updateTodoFolder: (id: string, body: { name?: string; project_id?: string | null }) => api.patch<TodoFolder>(`/todo-folders/${id}`, body).then((r) => r.data),
  sharePreview: (id: string, projectId: string) =>
    api.get<{ count: number; message: string }>(`/todo-folders/${id}/share-preview`, { params: { project_id: projectId } }).then((r) => r.data),
  deleteTodoFolder: (id: string, tasks?: 'move' | 'delete', to?: string) =>
    api.delete(`/todo-folders/${id}`, { params: { tasks, to } }).then(() => undefined),
  todoDefault: () => api.get<{ folder_id: string }>('/me/todo-default').then((r) => r.data),
  setTodoDefault: (folderId: string) => api.put<{ folder_id: string }>('/me/todo-default', { folder_id: folderId }).then((r) => r.data),
  todos: (folderId: string) => api.get<Todo[]>('/todos', { params: { folder_id: folderId } }).then((r) => r.data),
  dueSoonTodos: (today: string) => api.get<Todo[]>('/todos', { params: { due_soon: true, today } }).then((r) => r.data),
  addTodo: (body: TodoInput & { title: string }) => api.post<Todo>('/todos', body).then((r) => r.data),
  updateTodo: (id: string, body: TodoInput) => api.patch<Todo>(`/todos/${id}`, body).then((r) => r.data),
  deleteTodo: (id: string) => api.delete(`/todos/${id}`).then(() => undefined),
  todoPeople: (folderId: string) => api.get<{ user_id: string; name: string }[]>(`/todo-folders/${folderId}/people`).then((r) => r.data),
  me: () => api.get<Me>('/me').then((r) => r.data),
  listMembers: () => api.get<Member[]>('/members').then((r) => r.data),
  listNominees: () => api.get<NomineeRow[]>('/nominees').then((r) => r.data),
  addNominee: (body: { email: string; wait_days: number; inactivity_days: number | null; all_projects: boolean; project_ids: string[]; notify_now: boolean }) =>
    api.post<NomineeRow>('/nominees', body).then((r) => r.data),
  notifyNominee: (id: string) => api.post<NomineeRow>(`/nominees/${id}/notify`).then((r) => r.data),
  updateNominee: (id: string, body: { all_projects: boolean; project_ids: string[] }) =>
    api.patch<NomineeRow>(`/nominees/${id}`, body).then((r) => r.data),
  refuseNominee: (id: string) => api.post<NomineeRow>(`/nominees/${id}/refuse`).then((r) => r.data),
  removeNominee: (id: string) => api.delete(`/nominees/${id}`).then(() => undefined),
  myNominations: () => api.get<Nomination[]>('/nominations').then((r) => r.data),
  acceptNomination: (token: string) => api.post<Nomination>('/nominations/accept', { token }).then((r) => r.data),
  requestNomineeAccess: (id: string) => api.post<Nomination>(`/nominations/${id}/request`).then((r) => r.data),
  myReminders: () => api.get<{ days_before: number; default: boolean }>('/me/reminders').then((r) => r.data),
  deleteMyAccount: () => api.post<{ erase_on: string; grace_days: number }>('/me/delete-account').then((r) => r.data),
  myNotifications: () => api.get<NotificationSettings>('/me/notifications').then((r) => r.data),
  setMyNotifications: (body: NotificationSettingsUpdate) => api.put<NotificationSettings>('/me/notifications', body).then((r) => r.data),
  getOptionalFeatures: () => api.get<OptionalFeatures>('/me/optional-features').then((r) => r.data),
  setOptionalFeatures: (body: OptionalFeatures) => api.put<OptionalFeatures>('/me/optional-features', body).then((r) => r.data),
  getZakatSettings: () => api.get<ZakatSettings>('/zakat/settings').then((r) => r.data),
  saveZakatSettings: (body: ZakatSettingsUpdate) => api.put<ZakatSettings>('/zakat/settings', body).then((r) => r.data),
  getZakatCalendar: (year: number, calendar: ZakatCalendar, offset = 0) =>
    api.get<HijriYear>('/zakat/calendar', { params: { year, calendar, offset } }).then((r) => r.data),
  listZakatCards: () => api.get<ZakatCard[]>('/zakat/cards').then((r) => r.data),
  getZakatCard: (target: ZakatTarget) => api.get<ZakatCard | null>('/zakat/cards', { params: target }).then((r) => r.data),
  saveZakatCard: (body: ZakatCardSave) => api.put<ZakatCard>('/zakat/cards', body).then((r) => r.data),
  deleteZakatCard: (id: string) => api.delete(`/zakat/cards/${id}`).then(() => undefined),
  deleteAllZakatData: () => api.delete('/zakat/data', { data: { confirm: 'DELETE' } }).then(() => undefined),
  inbox: (before?: string) => api.get<InboxPage>('/me/inbox', { params: before ? { before } : {} }).then((r) => r.data),
  inboxCount: () => api.get<{ unread: number }>('/me/inbox/count').then((r) => r.data),
  markInboxRead: (body: InboxReadBody) => api.post('/me/inbox/read', body).then(() => undefined),
  promoOff: () => api.post('/me/inbox/promo-off').then(() => undefined),
  setTimeZone: (time_zone: string) => api.patch<Me>('/me/preferences', { time_zone }).then((r) => r.data),
  setMyReminders: (days_before: number) => api.put<{ days_before: number; default: boolean }>('/me/reminders', { days_before }).then((r) => r.data),
  myReferral: () => api.get<{ code: string; link: string; joined: number }>('/me/referral').then((r) => r.data),
  recordReferrer: (code: string) => api.post('/me/referred-by', { code }).then(() => undefined),
  recordSignupSource: (source: string) => api.post('/me/signup-source', { source }).then(() => undefined),
  signupReport: (days: number) => api.get<SignupReport>('/admin/signups', { params: { days } }).then((r) => r.data),
  memberRoles: () => api.get<{ role: string; builtin: boolean }[]>('/members/roles').then((r) => r.data),
  inviteMember: (body: { email: string; role: string; can_view_shadow: boolean; project_access: { project_id: string; access_level: AccessLevel }[] }) =>
    api.post<{ invited_email: string; invite_type: string | null }>('/members/invite', body).then((r) => r.data),
  updateMemberAccess: (sub: string, body: MemberAccessUpdate) =>
    api.patch<Member>(`/members/${encodeURIComponent(sub)}/access`, body).then((r) => r.data),
  listAccounts: () => api.get<Account[]>('/accounts').then((r) => r.data),
  createAccount: (body: AccountCreatePayload) =>
    api.post<Account>('/accounts', body).then((r) => r.data),
  updateAccount: (id: string, body: AccountUpdatePayload) =>
    api.patch<Account>(`/accounts/${id}`, body).then((r) => r.data),
  applyChartTemplate: (template: 'personal' | 'family' | 'business') =>
    api.post<{ created: number; skipped: number }>('/accounts/apply-template', { template }).then((r) => r.data),
  nextAccountCode: (params: NextCodeParams) =>
    api.get<{ code: string }>('/accounts/next-code', { params }).then((r) => r.data),
  getLedger: (id: string, params: LedgerParams) =>
    api
      .get<LedgerResponse>(`/accounts/${id}/ledger`, { params, paramsSerializer: { indexes: null } })
      .then((r) => r.data),
  /** Fetches the CSV with the auth header (a plain link could not send it); returns a blob. */
  ledgerCsvUrl: (id: string, params: LedgerParams) =>
    api
      .get<Blob>(`/accounts/${id}/ledger`, {
        params: { ...params, format: 'csv', limit: undefined, offset: undefined },
        paramsSerializer: { indexes: null },
        responseType: 'blob',
      })
      .then((r) => URL.createObjectURL(r.data)),
  listProjects: () => api.get<Project[]>('/projects').then((r) => r.data),
  listAllProjects: () =>
    api.get<Project[]>('/projects', { params: { include_archived: true } }).then((r) => r.data),
  createProject: (body: ProjectPayload & { name: string }) => api.post<Project>('/projects', body).then((r) => r.data),
  updateProject: (id: string, body: ProjectPayload) =>
    api.patch<Project>(`/projects/${id}`, body).then((r) => r.data),
  listInstruments: () => api.get<Instrument[]>('/instruments').then((r) => r.data),
  createInstrument: (body: InstrumentCreatePayload) =>
    api.post<Instrument>('/instruments', body).then((r) => r.data),
  listBudgets: () => api.get<Budget[]>('/budgets').then((r) => r.data),
  updateBudget: (id: string, body: { limit_amount?: number; carry_forward?: boolean }) =>
    api.patch<Budget>(`/budgets/${id}`, body).then((r) => r.data),
  deleteBudget: (id: string) => api.delete(`/budgets/${id}`).then(() => undefined),
  getPlan: (projectId: string, period: string) =>
    api.get<PlanView>(`/plans/${projectId}`, { params: { period } }).then((r) => r.data),
  setPlanFigure: (projectId: string, accountId: string, body: PlanFigureUpdate) =>
    api.put(`/plans/${projectId}/lines/${accountId}`, body).then(() => undefined),
  resetToSuggestion: (projectId: string, accountId: string, period: string) =>
    api.delete(`/plans/${projectId}/lines/${accountId}`, { params: { period } }).then(() => undefined),
  getOrgPlan: (period: string) => api.get<OrgPlanView>('/plans/organization', { params: { period } }).then((r) => r.data),
  getCashFlow: (params: { project_id?: string; months_back?: number; months_ahead?: number }) =>
    api.get<CashFlowView>('/plans/cash-flow', { params }).then((r) => r.data),
  createBudget: (body: BudgetCreatePayload) =>
    api.post<Budget>('/budgets', body).then((r) => r.data),
  listPayees: () => api.get<Payee[]>('/payees').then((r) => r.data),
  createPayee: (name: string) => api.post<Payee>('/payees', { name }).then((r) => r.data),
  listRules: () => api.get<Rule[]>('/rules').then((r) => r.data),
  createRule: (body: RuleCreatePayload) => api.post<Rule>('/rules', body).then((r) => r.data),
  updateRule: (id: string, body: Partial<RuleCreatePayload>) =>
    api.patch<Rule>(`/rules/${id}`, body).then((r) => r.data),
  deleteRule: (id: string) => api.delete(`/rules/${id}`).then(() => undefined),
  getReport: (name: ReportName, params: object) =>
    api
      .get<ReportData>(`/reports/${name}`, { params, paramsSerializer: { indexes: null } })
      .then((r) => r.data),
  /** Fetches the file with the auth header; returns an object URL. */
  exportReport: (name: ReportName, params: object, format: 'csv' | 'xlsx') =>
    api
      .get<Blob>(`/reports/${name}`, {
        params: { ...params, format },
        paramsSerializer: { indexes: null },
        responseType: 'blob',
      })
      .then((r) => URL.createObjectURL(r.data)),
  listActivity: (params: { action?: string; limit?: number; offset?: number }) =>
    api.get<ActivityRow[]>('/activity', { params }).then((r) => r.data),
  /** Fetches the export with the auth header; returns an object URL. */
  restorePossible: () => api.get<{ possible: boolean }>('/restore/possible').then((r) => r.data),
  restoreBackup: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api.post<{ restored: Record<string, number>; notes?: string[] }>('/restore', form, { headers: { 'Content-Type': 'multipart/form-data' } }).then((r) => r.data)
  },
  downloadExport: (kind: 'data' | 'transactions.csv') =>
    api.get<Blob>(`/export/${kind}`, { responseType: 'blob' }).then((r) => URL.createObjectURL(r.data)),
  reportEntries: (params: object) =>
    api
      .get<EntriesData>('/reports/entries', { params, paramsSerializer: { indexes: null } })
      .then((r) => r.data),
  exchangeDifference: (params: object) =>
    api
      .get<FxDifferenceData>('/reports/exchange-difference', { params, paramsSerializer: { indexes: null } })
      .then((r) => r.data),
  listCurrencies: () => api.get<Currency[]>('/currencies').then((r) => r.data),
  listExchangeRates: (offset: number) =>
    api.get<ExchangeRate[]>('/exchange-rates', { params: { limit: 100, offset } }).then((r) => r.data),
  /** One pair's rates, newest first (used to warn before a save replaces one). */
  listPairRates: (base: string, quote: string) =>
    api.get<ExchangeRate[]>('/exchange-rates', { params: { base, quote, limit: 200 } }).then((r) => r.data),
  /** Fetch today's rates from the public feed (owners and admins). */
  refreshRates: () => api.post<{ added: number; as_of: string }>('/exchange-rates/refresh').then((r) => r.data),
  saveExchangeRate: (body: { base_currency: string; quote_currency: string; rate: string; as_of_date: string }) =>
    api.post<ExchangeRate>('/exchange-rates', body).then((r) => r.data),
  deleteExchangeRate: (id: string) => api.delete(`/exchange-rates/${id}`).then(() => undefined),
  orgSettings: () => api.get<OrgSettings>('/households/current/settings').then((r) => r.data),
  setBaseCurrency: (base_currency: string) =>
    api.put('/households/current/base-currency', { base_currency }).then(() => undefined),
  setFiscalYear: (month: number) => api.put('/households/current/fiscal-year', { month }).then(() => undefined),
  setReportCurrency: (currency: string | null) =>
    api.put('/me/report-currency', { currency }).then(() => undefined),
  saveStatementPassword: (accountId: string, password: string) =>
    api.put<Account>(`/accounts/${accountId}/statement-password`, { password }).then((r) => r.data),
  removeStatementPassword: (accountId: string) =>
    api.delete<Account>(`/accounts/${accountId}/statement-password`).then((r) => r.data),
  listStatementLayouts: () => api.get<StatementLayout[]>('/statement-layouts').then((r) => r.data),
  createStatementLayout: (body: StatementLayoutIn) =>
    api.post<StatementLayout>('/statement-layouts', body).then((r) => r.data),
  updateStatementLayout: (id: string, body: Partial<StatementLayoutIn>) =>
    api.patch<StatementLayout>(`/statement-layouts/${id}`, body).then((r) => r.data),
  deleteStatementLayout: (id: string) => api.delete(`/statement-layouts/${id}`).then(() => undefined),
  offerStatementLayout: (id: string) =>
    api.post<StatementLayout>(`/statement-layouts/${id}/offer`).then((r) => r.data),
  withdrawLayoutOffer: (id: string) =>
    api.post<StatementLayout>(`/statement-layouts/${id}/withdraw-offer`).then((r) => r.data),
  /** The layout this card's PDF statements are checked with, or none. */
  setCardLayout: (accountId: string, layoutId: string | null) =>
    api.put<Account>(`/accounts/${accountId}/statement-layout`, { layout_id: layoutId }).then((r) => r.data),
  /** A statement's totals checked with a layout, from the lines its preview already read (no second upload). */
  checkStatementLayout: (id: string, body: { other_lines: OtherLine[]; amounts: string[] }) =>
    api.post<StatementTotalsResult>(`/statement-layouts/${id}/check`, body).then((r) => r.data),
  adminListLayouts: (status: 'offered' | 'shared') =>
    api.get<AdminStatementLayout[]>('/admin/statement-layouts', { params: { status } }).then((r) => r.data),
  adminShareLayout: (id: string) =>
    api.post<AdminStatementLayout>(`/admin/statement-layouts/${id}/share`).then((r) => r.data),
  adminDeclineLayout: (id: string, note: string) =>
    api.post<AdminStatementLayout>(`/admin/statement-layouts/${id}/decline`, { note }).then((r) => r.data),
  adminEditLayout: (id: string, body: Partial<StatementLayoutIn>) =>
    api.patch<AdminStatementLayout>(`/admin/statement-layouts/${id}`, body).then((r) => r.data),
  adminWithdrawLayout: (id: string) =>
    api.post<AdminStatementLayout>(`/admin/statement-layouts/${id}/withdraw`).then((r) => r.data),
  previewImport: (form: FormData) =>
    api.post<ImportPreviewResponse>('/transactions/import/preview', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }).then((r) => r.data),
  confirmImport: (body: {
    project_id: string
    source_account_id: string
    currency: string
    rows: ImportConfirmRow[]
  }) => api.post<{ created_count: number }>('/transactions/import/confirm', body).then((r) => r.data),
  listVaults: () => api.get<Vault[]>('/vaults').then((r) => r.data),
  /** The secret in clear; every call is written to the audit log. */
  revealVault: (id: string) => api.post<{ id: string; value: string }>(`/vaults/${id}/reveal`).then((r) => r.data),
  deleteVault: (id: string) => api.delete(`/vaults/${id}`).then(() => undefined),
  createVault: (body: VaultCreatePayload) =>
    api.post<Vault>('/vaults', body).then((r) => r.data),
  listTransactions: (project_id?: string) =>
    api.get<Transaction[]>('/transactions', { params: project_id ? { project_id } : {} }).then((r) => r.data),
  createTransaction: (body: TxnBody) => api.post<Transaction>('/transactions', body).then((r) => r.data),
  /** Paged search; the total row count comes from the X-Total-Count header. */
  searchTransactions: (params: TxnFilters) =>
    api.get<Transaction[]>('/transactions', { params }).then((r) => ({
      items: r.data,
      total: Number(r.headers['x-total-count'] ?? r.data.length),
    })),
  getTransaction: (id: string) => api.get<Transaction>(`/transactions/${id}`).then((r) => r.data),
  updateTransaction: (id: string, body: Partial<TxnBody>) =>
    api.patch<Transaction>(`/transactions/${id}`, body).then((r) => r.data),
  postTransaction: (id: string) => api.post<Transaction>(`/transactions/${id}/post`).then((r) => r.data),
  voidTransaction: (id: string, reason: string) =>
    api.post<Transaction>(`/transactions/${id}/void`, { reason }).then((r) => r.data),
  /** Atomic void + replacement. The body must say status "posted" explicitly. */
  correctTransaction: (id: string, body: TxnBody) =>
    api.post<Transaction>(`/transactions/${id}/correct`, { ...body, status: 'posted' }).then((r) => r.data),
  reverseTransaction: (id: string, date: string | null) =>
    api.post<Transaction>(`/transactions/${id}/reverse`, { date }).then((r) => r.data),
  createCurrencyTransfer: (body: CurrencyTransferBody) =>
    api.post<CurrencyTransfer>('/currency-transfers', body).then((r) => r.data),
  /** Voids both halves and posts the corrected transfer in one step; `id` is either half. */
  correctCurrencyTransfer: (id: string, body: CurrencyTransferBody) =>
    api.post<CurrencyTransfer>(`/transactions/${id}/correct-transfer`, body).then((r) => r.data),
  /** What one unit of `from` was worth in `to` on a day; null when no rate is saved. */
  dayRate: (from: string, to: string, date: string): Promise<number | null> =>
    api.get<{ rate: string }>('/exchange-rates/convert', { params: { from, to, amount: 1, date } })
      .then((r) => Number(r.data.rate))
      .catch((e: { response?: { status?: number } }) => {
        if (e.response?.status === 404) return null
        throw e
      }),
  transactionHistory: (id: string) =>
    api.get<TxnHistoryEntry[]>(`/transactions/${id}/history`).then((r) => r.data),
  uploadAttachment: (id: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api
      .post<Transaction>(`/transactions/${id}/attachment`, form, { headers: { 'Content-Type': 'multipart/form-data' } })
      .then((r) => r.data)
  },
  /** Fetched with the auth header (a plain link could not send it); returns an object URL. */
  attachmentUrl: (id: string) =>
    api.get<Blob>(`/transactions/${id}/attachment`, { responseType: 'blob' }).then((r) => URL.createObjectURL(r.data)),
  deleteAttachment: (id: string) => api.delete(`/transactions/${id}/attachment`).then(() => undefined),
  listHoldings: () => api.get<Holding[]>('/holdings').then((r) => r.data),
  getHolding: (id: string) => api.get<HoldingDetail>(`/holdings/${id}`).then((r) => r.data),
  createHolding: (body: { name: string; kind: HoldingKind; project_id: string; currency: string; symbol?: string | null; deposit?: DepositIn | null } & HoldingSettings) =>
    api.post<Holding>('/holdings', body).then((r) => r.data),
  addTrade: (id: string, body: { kind: string; on: string; units?: string; amount?: string; pay_account_id?: string | null; note?: string | null }) =>
    api.post<HoldingDetail>(`/holdings/${id}/trades`, body).then((r) => r.data),
  addPrice: (id: string, body: { as_of: string; price: string }) => api.post<HoldingDetail>(`/holdings/${id}/prices`, body).then((r) => r.data),
  confirmDepositEvent: (id: string, eventId: string, body: DepositConfirm) => api.post<HoldingDetail>(`/holdings/${id}/events/${eventId}/confirm`, body).then((r) => r.data),
  skipDepositEvent: (id: string, eventId: string) => api.post<HoldingDetail>(`/holdings/${id}/events/${eventId}/skip`).then((r) => r.data),
  closeDeposit: (id: string, body: DepositClose) => api.post<HoldingDetail>(`/holdings/${id}/close`, body).then((r) => r.data),
  depositUpcoming: (days = 30) => api.get<DepositUpcoming[]>('/deposits/upcoming', { params: { days } }).then((r) => r.data),
  deleteHolding: (id: string) => api.delete(`/holdings/${id}`).then(() => undefined),
  updateHolding: (id: string, body: HoldingSettings) => api.patch<HoldingDetail>(`/holdings/${id}`, body).then((r) => r.data),
  addHoldingDocument: (id: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api.post<HoldingDetail>(`/holdings/${id}/documents`, form, { headers: { 'Content-Type': 'multipart/form-data' } }).then((r) => r.data)
  },
  holdingDocumentUrl: (id: string, docId: string) =>
    api.get<Blob>(`/holdings/${id}/documents/${docId}`, { responseType: 'blob' }).then((r) => URL.createObjectURL(r.data)),
  deleteHoldingDocument: (id: string, docId: string) => api.delete<HoldingDetail>(`/holdings/${id}/documents/${docId}`).then((r) => r.data),
  revaluation: (params: { date_to: string; currency?: string; project_ids?: string[] }) =>
    api.get<RevaluationReport>('/reports/revaluation', { params, paramsSerializer: { indexes: null } }).then((r) => r.data),
  portfolioHistory: (params: { months?: number; benchmark_rate?: string }) => api.get<PortfolioHistory>('/portfolio/history', { params }).then((r) => r.data),
  listLendings: () => api.get<Lending[]>('/lendings').then((r) => r.data),
  getLending: (id: string) => api.get<LendingDetail>(`/lendings/${id}`).then((r) => r.data),
  createLending: (body: { person: string; project_id: string; currency: string; lent_on: string; amount: string; pay_account_id: string; due_on?: string | null; interest_rate?: string | null; notes?: string | null } & LendingContacts) =>
    api.post<LendingDetail>('/lendings', body).then((r) => r.data),
  /** a field left out stays as it is; null clears it */
  updateLending: (id: string, body: { due_on?: string | null; interest_rate?: string | null; notes?: string | null } & LendingContacts) => api.patch<LendingDetail>(`/lendings/${id}`, body).then((r) => r.data),
  addLendingDocument: (id: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api.post<LendingDetail>(`/lendings/${id}/documents`, form, { headers: { 'Content-Type': 'multipart/form-data' } }).then((r) => r.data)
  },
  lendingDocumentUrl: (id: string, docId: string) =>
    api.get<Blob>(`/lendings/${id}/documents/${docId}`, { responseType: 'blob' }).then((r) => URL.createObjectURL(r.data)),
  deleteLendingDocument: (id: string, docId: string) => api.delete<LendingDetail>(`/lendings/${id}/documents/${docId}`).then((r) => r.data),
  /** records a "prepared by you" reminder and returns the message for the WhatsApp or mail link */
  prepareReminder: (id: string, channel: 'email' | 'whatsapp') =>
    api.post<{ subject: string; text: string }>(`/lendings/${id}/reminders/prepared`, { channel }).then((r) => r.data),
  debtSettings: () => api.get<DebtSettings>('/debt-reminders/settings').then((r) => r.data),
  saveDebtSettings: (body: DebtSettingsIn) => api.put<DebtSettings>('/debt-reminders/settings', body).then((r) => r.data),
  /** one level's email filled with sample values, with the stop line and footer the server adds */
  previewDebtEmail: (body: { level: number; subject: string | null; body: string | null }) =>
    api.post<DebtPreview>('/debt-reminders/preview', body).then((r) => r.data),
  accountReminders: (accountId: string) => api.get<DebtorSetup>(`/accounts/${accountId}/reminders`).then((r) => r.data),
  saveAccountReminders: (accountId: string, body: DebtorSetupIn) =>
    api.put<DebtorSetup>(`/accounts/${accountId}/reminders`, body).then((r) => r.data),
  addLendingEntry: (id: string, body: { kind: LendingEntryKind; on: string; principal: string; interest?: string; pay_account_id?: string | null; note?: string | null }) =>
    api.post<LendingDetail>(`/lendings/${id}/entries`, body).then((r) => r.data),
  portfolio: () => api.get<Portfolio>('/portfolio').then((r) => r.data),
  gains: (params: { date_from?: string; date_to?: string; long_term_days?: number }) => api.get<GainsReport>('/portfolio/gains', { params }).then((r) => r.data),
  listGoals: () => api.get<Goal[]>('/goals').then((r) => r.data),
  createGoal: (body: { name: string; target_amount: string; currency: string; target_date?: string | null; account_id?: string | null }) =>
    api.post<Goal>('/goals', body).then((r) => r.data),
  updateGoal: (id: string, body: Partial<{ name: string; target_amount: string; target_date: string | null; account_id: string | null }>) =>
    api.patch<Goal>(`/goals/${id}`, body).then((r) => r.data),
  deleteGoal: (id: string) => api.delete(`/goals/${id}`).then(() => undefined),
  listLoans: () => api.get<LoanSummary[]>('/loans').then((r) => r.data),
  getLoan: (id: string) => api.get<LoanDetail>(`/loans/${id}`).then((r) => r.data),
  createLoan: (body: LoanInput) => api.post<LoanDetail>('/loans', body).then((r) => r.data),
  prepayLoan: (id: string, body: { amount: string; on: string; mode: 'reduce_tenure' | 'reduce_emi' }) =>
    api.post<LoanDetail>(`/loans/${id}/prepay`, body).then((r) => r.data),
  skipLoanInstallment: (id: string, installmentId: string) =>
    api.post<LoanDetail>(`/loans/${id}/installments/${installmentId}/skip`).then((r) => r.data),
  runDueLoans: () => api.post<{ posted: number }>('/loans/run-due').then((r) => r.data),
  deleteLoan: (id: string) => api.delete(`/loans/${id}`).then(() => undefined),
  reconciliationState: (accountId: string) =>
    api.get<ReconciliationState>(`/accounts/${accountId}/reconciliation`).then((r) => r.data),
  startReconciliation: (accountId: string, body: { statement_date: string; statement_balance: string; currency?: string }) =>
    api.post<Reconciliation>(`/accounts/${accountId}/reconciliations`, body).then((r) => r.data),
  updateReconciliation: (id: string, body: { statement_date?: string; statement_balance?: string }) =>
    api.patch<Reconciliation>(`/reconciliations/${id}`, body).then((r) => r.data),
  clearReconLines: (id: string, line_ids: string[], cleared: boolean) =>
    api.post<Reconciliation>(`/reconciliations/${id}/clear`, { line_ids, cleared }).then((r) => r.data),
  completeReconciliation: (id: string) => api.post<Reconciliation>(`/reconciliations/${id}/complete`).then((r) => r.data),
  reopenReconciliation: (id: string) => api.post<Reconciliation>(`/reconciliations/${id}/reopen`).then((r) => r.data),
  cancelReconciliation: (id: string) => api.delete(`/reconciliations/${id}`).then(() => undefined),
  listRecurring: () => api.get<RecurringEntry[]>('/recurring').then((r) => r.data),
  recurringPeople: (projectId: string) =>
    api.get<{ user_id: string; name: string }[]>('/recurring/people', { params: { project_id: projectId } }).then((r) => r.data),
  createRecurring: (body: RecurringPayload) => api.post<RecurringEntry>('/recurring', body).then((r) => r.data),
  updateRecurring: (id: string, body: RecurringUpdate) => api.patch<RecurringEntry>(`/recurring/${id}`, body).then((r) => r.data),
  deleteRecurring: (id: string) => api.delete(`/recurring/${id}`).then(() => undefined),
  runDueRecurring: () => api.post<RunResult>('/recurring/run-due').then((r) => r.data),
  runRecurringNow: (id: string) => api.post<RecurringEntry>(`/recurring/${id}/run`).then((r) => r.data),
  skipRecurring: (id: string) => api.post<RecurringEntry>(`/recurring/${id}/skip`).then((r) => r.data),
  listTemplates: () => api.get<Template[]>('/templates').then((r) => r.data),
  createTemplate: (body: TemplatePayload) => api.post<Template>('/templates', body).then((r) => r.data),
  deleteTemplate: (id: string) => api.delete(`/templates/${id}`).then(() => undefined),
  getLockDate: () =>
    api.get<{ lock_date: string | null }>('/households/current/lock-date').then((r) => r.data.lock_date),
  setLockDate: (lock_date: string | null) =>
    api.put<{ lock_date: string | null }>('/households/current/lock-date', { lock_date }).then((r) => r.data.lock_date),
}

export interface SignupRow { key: string; signups: number; first_entry: number; shared: number }
export interface SignupReport { since: string; totals: SignupRow; by_day: SignupRow[]; by_source: SignupRow[] }

export interface NomineeRow {
  id: string; email: string; status: 'invited' | 'ready' | 'requested' | 'open'
  wait_days: number; inactivity_days: number | null; requested_by: string | null
  opens_at: string | null; opened_at: string | null
  all_projects: boolean; projects: { id: string; name: string; archived: boolean }[]
  /** false while the owner has chosen not to tell them */
  notified: boolean
}
export interface Nomination {
  id: string; org_id: string; org_name: string; status: NomineeRow['status']; wait_days: number; opens_at: string | null
  all_projects: boolean; project_names: string[]
}
