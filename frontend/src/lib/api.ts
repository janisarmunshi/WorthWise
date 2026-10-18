import axios from 'axios'
import { revokeAndSignOut, refreshAccessToken, tokenStore } from './auth'

// Vite proxies /api -> the local worthWise backend (see vite.config.ts).
export const api = axios.create({ baseURL: '/api/v1' })

api.interceptors.request.use((config) => {
  const accessToken = tokenStore.getAccessToken()
  if (accessToken) {
    config.headers.set('Authorization', `Bearer ${accessToken}`)
  }
  return config
})

// On a 401, try exactly one silent refresh + retry before giving up and signing out —
// avoids booting the user to the login screen just because the 15-min access token expired.
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const { config, response } = error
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
}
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
  opening_balance: string
  current_balance: string
}
export interface AccountCreatePayload {
  code?: string | null
  name: string
  type?: string
  subtype?: string | null
  parent_account_id?: string | null
  normal_balance?: string
  currency?: string | null
  opening_balance?: number
  opening_as_of?: string | null
  opening_project_id?: string | null
}
export interface AccountUpdatePayload {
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
  balance: string
  is_reversal: boolean
  is_replacement: boolean
  is_opening: boolean
  restricted: boolean
}
export interface LedgerResponse {
  account: Account
  opening_balance: string
  closing_balance: string
  total_debit: string
  total_credit: string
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
  spent: string
  is_over_budget: boolean
}

export interface BudgetCreatePayload {
  project_id: string | null
  name: string
  kind: string
  currency: string
  period: string
  limit_amount: number
  notes: string | null
}

export interface CategoryBudget {
  account_id: string
  account_code: string
  account_name: string
  account_type: string
  period: string
  allocated: string
  carryover_mode: 'rollover' | 'reset'
  hold_for_next_month: boolean
  activity: string
  available: string
}
export interface CategoryBudgetSetPayload {
  allocated: number
  carryover_mode: 'rollover' | 'reset'
  hold_for_next_month: boolean
}
export interface BudgetSummary {
  period: string
  to_budget: string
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

export interface NetWorthReport {
  dates: string[]
  trend: { date: string; assets: string; liabilities: string; net_worth: string }[]
  by_account: { account_id: string; account_name: string; points: string[] }[]
}
export interface CashFlowReport {
  buckets: { period: string; income: string; expense: string }[]
}
export interface SpendingReport {
  categories: { account_id: string; account_code: string; account_name: string; amount: string }[]
  total: string
}
export interface CalendarReport {
  days: { date: string; income: string; expense: string }[]
}

export interface ImportPreviewRow {
  row_number: number
  date: string
  amount: string
  payee_name: string
  notes: string | null
  account_id: string | null
}
export interface ImportPreviewResponse {
  project_id: string
  source_account_id: string
  currency: string
  rows: ImportPreviewRow[]
}
export interface ImportConfirmRow {
  date: string
  amount: number
  payee_name: string
  notes?: string | null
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
export const wwApi = {
  me: () => api.get<Me>('/me').then((r) => r.data),
  listMembers: () => api.get<Member[]>('/members').then((r) => r.data),
  updateMemberAccess: (sub: string, body: MemberAccessUpdate) =>
    api.patch<Member>(`/members/${encodeURIComponent(sub)}/access`, body).then((r) => r.data),
  listAccounts: () => api.get<Account[]>('/accounts').then((r) => r.data),
  createAccount: (body: AccountCreatePayload) =>
    api.post<Account>('/accounts', body).then((r) => r.data),
  updateAccount: (id: string, body: AccountUpdatePayload) =>
    api.patch<Account>(`/accounts/${id}`, body).then((r) => r.data),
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
  createBudget: (body: BudgetCreatePayload) =>
    api.post<Budget>('/budgets', body).then((r) => r.data),
  listCategoryBudgets: (period: string) =>
    api.get<CategoryBudget[]>('/category-budgets', { params: { period } }).then((r) => r.data),
  getBudgetSummary: (period: string) =>
    api.get<BudgetSummary>('/budget-summary', { params: { period } }).then((r) => r.data),
  setCategoryBudget: (accountId: string, period: string, body: CategoryBudgetSetPayload) =>
    api.put<CategoryBudget>(`/category-budgets/${accountId}`, body, { params: { period } }).then((r) => r.data),
  listPayees: () => api.get<Payee[]>('/payees').then((r) => r.data),
  createPayee: (name: string) => api.post<Payee>('/payees', { name }).then((r) => r.data),
  listRules: () => api.get<Rule[]>('/rules').then((r) => r.data),
  createRule: (body: RuleCreatePayload) => api.post<Rule>('/rules', body).then((r) => r.data),
  updateRule: (id: string, body: Partial<RuleCreatePayload>) =>
    api.patch<Rule>(`/rules/${id}`, body).then((r) => r.data),
  deleteRule: (id: string) => api.delete(`/rules/${id}`).then(() => undefined),
  getNetWorthReport: (params: { date_from: string; date_to: string }) =>
    api.get<NetWorthReport>('/reports/net-worth', { params }).then((r) => r.data),
  getCashFlowReport: (params: { date_from: string; date_to: string; bucket?: string }) =>
    api.get<CashFlowReport>('/reports/cash-flow', { params }).then((r) => r.data),
  getSpendingReport: (params: { date_from: string; date_to: string }) =>
    api.get<SpendingReport>('/reports/spending', { params }).then((r) => r.data),
  getCalendarReport: (month: string) =>
    api.get<CalendarReport>('/reports/calendar', { params: { month } }).then((r) => r.data),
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
  listTemplates: () => api.get<Template[]>('/templates').then((r) => r.data),
  createTemplate: (body: TemplatePayload) => api.post<Template>('/templates', body).then((r) => r.data),
  deleteTemplate: (id: string) => api.delete(`/templates/${id}`).then(() => undefined),
  getLockDate: () =>
    api.get<{ lock_date: string | null }>('/households/current/lock-date').then((r) => r.data.lock_date),
  setLockDate: (lock_date: string | null) =>
    api.put<{ lock_date: string | null }>('/households/current/lock-date', { lock_date }).then((r) => r.data.lock_date),
}
