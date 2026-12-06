import { detailsProblem, type DetailsForm, type DetailKind } from '@/lib/accountDetails'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'

/** Bank, card and wallet details for an account; card fields appear for cards. */
export function AccountDetailsFields({ value, onChange }: { value: DetailsForm; onChange: (v: DetailsForm) => void }) {
  const set = (patch: Partial<DetailsForm>) => onChange({ ...value, ...patch })
  const problem = detailsProblem(value)
  return (
    <fieldset className="col-span-2 border border-slate-200 rounded-lg p-2 space-y-2">
      <legend className="text-xs text-slate-600 px-1">Bank, card or wallet details (optional)</legend>
      <div className="grid grid-cols-2 gap-2">
        <select aria-label="Account kind" value={value.kind} onChange={(e) => set({ kind: e.target.value as DetailKind })} className={`${field} bg-white`}>
          <option value="">Kind of account…</option>
          <option value="bank">Bank account</option>
          <option value="card">Credit card</option>
          <option value="wallet">Wallet</option>
          <option value="cash">Cash</option>
        </select>
        <input aria-label="Bank name" value={value.bankName} onChange={(e) => set({ bankName: e.target.value })} placeholder="Bank or issuer" className={field} />
        <input aria-label="Masked number" value={value.masked} onChange={(e) => set({ masked: e.target.value })} placeholder="Last 4 digits, e.g. XXXX1234" className={field} />
        <input aria-label="IFSC" value={value.ifsc} onChange={(e) => set({ ifsc: e.target.value })} placeholder="IFSC (optional)" className={field} />
        {value.kind === 'card' && (
          <>
            <input aria-label="Statement day" inputMode="numeric" value={value.statementDay} onChange={(e) => set({ statementDay: e.target.value })} placeholder="Statement day (1-31)" className={field} />
            <input aria-label="Due day" inputMode="numeric" value={value.dueDay} onChange={(e) => set({ dueDay: e.target.value })} placeholder="Payment due day (1-31)" className={field} />
            <input aria-label="Credit limit" inputMode="decimal" value={value.creditLimit} onChange={(e) => set({ creditLimit: e.target.value })} placeholder="Credit limit" className={field} />
            <input aria-label="Minimum due percent" inputMode="decimal" value={value.minPercent} onChange={(e) => set({ minPercent: e.target.value })} placeholder="Minimum due % (e.g. 5)" className={field} />
          </>
        )}
      </div>
      {problem && <p className="text-xs text-rose-600" role="status">{problem}</p>}
    </fieldset>
  )
}
