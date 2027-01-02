import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { wwApi, type HoldingKind, type ZakatCard, type ZakatCardSave } from '@/lib/api'
import { errorText } from '@/lib/errors'
import { normalizeAmount } from '@/lib/txnForm'
import { useOrgKey, useSession } from '@/lib/store'
import { showZakatTab } from '@/lib/zakat'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'

export const USAGES = [
  { value: 'personal', label: 'Personal use' },
  { value: 'investment', label: 'Investment / held for value' },
  { value: 'business', label: 'Business / commercial use' },
  { value: 'resale', label: 'Held for resale / trading' },
  { value: 'other', label: 'Other / not sure' },
]
export const DETAILS = [
  { value: 'residence', label: 'Personal residence' },
  { value: 'rental', label: 'Rental property' },
  { value: 'resale', label: 'Held for resale' },
  { value: 'investment', label: 'Investment property' },
  { value: 'under_construction', label: 'Under construction' },
  { value: 'agricultural', label: 'Agricultural land' },
  { value: 'land_personal', label: 'Land for personal use' },
  { value: 'other', label: 'Other' },
]
const FORMS = [
  { value: 'jewellery', label: 'Jewellery' },
  { value: 'investment', label: 'Coins or bars (investment)' },
  { value: 'utensil', label: 'Utensils or household items' },
]
const PURITIES = ['24K', '22K', '21K', '18K'] as const
const ALLOWANCES = [
  { value: '0', label: 'None' },
  { value: '2', label: 'Stone-studded (2%)' },
  { value: '25', label: 'Kundan (25%)' },
  { value: 'custom', label: 'Custom' },
]

type Metal = '' | 'gold' | 'silver'
type Purity = '' | (typeof PURITIES)[number] | 'other'
type Form = '' | 'jewellery' | 'investment' | 'utensil'

/** What the Zakat part of the asset form holds, as typed. */
export interface ZakatDraft {
  usage: string
  detail: string
  share: string
  metal: Metal
  weight: string
  purity: Purity
  fraction: string
  form: Form
  allowance: string // '0' | '2' | '25' | 'custom'
  allowanceCustom: string
}

const DETAIL_KINDS: HoldingKind[] = ['property', 'other']
const metalFor = (kind: HoldingKind, chosen: Metal): Metal => (kind === 'gold' ? 'gold' : kind === 'other' ? chosen : '')

export function emptyZakatDraft(kind: HoldingKind): ZakatDraft {
  return { usage: '', detail: '', share: '100', metal: kind === 'gold' ? 'gold' : '', weight: '', purity: '', fraction: '', form: '', allowance: '0', allowanceCustom: '' }
}

export function draftFromCard(card: ZakatCard): ZakatDraft {
  const allowance = Number(card.weight_allowance_pct)
  const preset = ['0', '2', '25'].includes(String(allowance))
  return {
    usage: card.usage ?? '', detail: card.detail ?? '', share: String(Number(card.share_pct)),
    metal: card.metal ?? '', weight: card.weight_g ? String(Number(card.weight_g)) : '',
    purity: card.purity ?? '', fraction: card.purity === 'other' && card.purity_fraction ? String(Number(card.purity_fraction)) : '',
    form: card.form ?? '', allowance: preset ? String(allowance) : 'custom', allowanceCustom: preset ? '' : String(allowance),
  }
}

/** The card to save for this holding; metal fields only go with gold, or an "other" holding marked gold or silver. */
export function toCardSave(d: ZakatDraft, kind: HoldingKind, holdingId: string): ZakatCardSave {
  const metal = metalFor(kind, d.metal)
  const body: ZakatCardSave = {
    holding_id: holdingId,
    usage: d.usage || null,
    detail: DETAIL_KINDS.includes(kind) ? d.detail || null : null,
    share_pct: normalizeAmount(d.share) ?? '100',
  }
  if (!metal) return body
  const allowance = d.allowance === 'custom' ? normalizeAmount(d.allowanceCustom) ?? '0' : d.allowance
  return {
    ...body,
    metal,
    weight_g: normalizeAmount(d.weight) ?? null,
    purity: d.purity || null,
    purity_fraction: d.purity === 'other' ? normalizeAmount(d.fraction) ?? null : null,
    form: d.form || null,
    weight_allowance_pct: allowance,
  }
}

/** True when the signed-in person switched Zakat Manager on (and is not in a nominee view). */
export function useZakatOn(): boolean {
  const viewing = useSession((s) => s.viewingAs)
  const sub = useSession((s) => s.claims?.sub)
  const me = useQuery({ queryKey: ['me', sub], queryFn: wwApi.me, enabled: !viewing })
  return showZakatTab(me.data, viewing)
}

/** The Zakat fields for one holding (the form around it saves them). */
export function ZakatCardFields({ kind, value, onChange }: { kind: HoldingKind; value: ZakatDraft; onChange: (d: ZakatDraft) => void }) {
  const set = (patch: Partial<ZakatDraft>) => onChange({ ...value, ...patch })
  const metal = metalFor(kind, value.metal)
  return (
    <div className="grid gap-2 sm:grid-cols-2 mt-2">
      <label className="text-xs text-slate-600 space-y-1">How you use it
        <select aria-label="Zakat usage" value={value.usage} onChange={(e) => set({ usage: e.target.value })} className={`${field} bg-white w-full`}>
          <option value="">Choose…</option>{USAGES.map((u) => <option key={u.value} value={u.value}>{u.label}</option>)}
        </select>
      </label>
      {DETAIL_KINDS.includes(kind) && (
        <label className="text-xs text-slate-600 space-y-1">What it is
          <select aria-label="Zakat category" value={value.detail} onChange={(e) => set({ detail: e.target.value })} className={`${field} bg-white w-full`}>
            <option value="">Choose…</option>{DETAILS.map((u) => <option key={u.value} value={u.value}>{u.label}</option>)}
          </select>
        </label>
      )}
      <label className="text-xs text-slate-600 space-y-1">Your share
        <span className="flex items-center gap-1"><input aria-label="Your share" inputMode="decimal" value={value.share} onChange={(e) => set({ share: e.target.value })} className={`${field} w-20 text-right`} />%</span>
      </label>
      {kind === 'other' && (
        <label className="text-xs text-slate-600 space-y-1">Gold or silver
          <select aria-label="Metal" value={value.metal} onChange={(e) => set({ metal: e.target.value as Metal })} className={`${field} bg-white w-full`}>
            <option value="">Neither</option><option value="gold">Gold</option><option value="silver">Silver</option>
          </select>
        </label>
      )}
      {metal && <>
        <label className="text-xs text-slate-600 space-y-1">Weight
          <span className="flex items-center gap-1"><input aria-label="Weight in grams" inputMode="decimal" value={value.weight} onChange={(e) => set({ weight: e.target.value })} className={`${field} w-28 text-right`} />g</span>
        </label>
        <label className="text-xs text-slate-600 space-y-1">Purity
          <span className="flex items-center gap-1">
            <select aria-label="Purity" value={value.purity} onChange={(e) => set({ purity: e.target.value as Purity })} className={`${field} bg-white`}>
              <option value="">Choose…</option>{PURITIES.map((p) => <option key={p} value={p}>{p}</option>)}<option value="other">Other</option>
            </select>
            {value.purity === 'other' && <input aria-label="Purity fraction" inputMode="decimal" value={value.fraction} onChange={(e) => set({ fraction: e.target.value })} placeholder="e.g. 0.585" className={`${field} w-24 text-right`} />}
          </span>
        </label>
        <label className="text-xs text-slate-600 space-y-1">Form
          <select aria-label="Form" value={value.form} onChange={(e) => set({ form: e.target.value as Form })} className={`${field} bg-white w-full`}>
            <option value="">Choose…</option>{FORMS.map((f) => <option key={f.value} value={f.value}>{f.label}</option>)}
          </select>
        </label>
        <label className="text-xs text-slate-600 space-y-1">Weight that is not metal
          <span className="flex items-center gap-1">
            <select aria-label="Weight allowance" value={value.allowance} onChange={(e) => set({ allowance: e.target.value })} className={`${field} bg-white`}>
              {ALLOWANCES.map((a) => <option key={a.value} value={a.value}>{a.label}</option>)}
            </select>
            {value.allowance === 'custom' && <><input aria-label="Custom weight allowance" inputMode="decimal" value={value.allowanceCustom} onChange={(e) => set({ allowanceCustom: e.target.value })} className={`${field} w-16 text-right`} />%</>}
          </span>
        </label>
      </>}
    </div>
  )
}

/** The Zakat part of an existing holding: your own card, saved on its own. Nobody else sees it. */
export function HoldingZakatCard({ holdingId, kind }: { holdingId: string; kind: HoldingKind }) {
  const k = useOrgKey()
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const key = k('zakat', 'card', holdingId)
  const q = useQuery({ queryKey: key, queryFn: () => wwApi.getZakatCard({ holding_id: holdingId }), enabled: open })
  const [draft, setDraft] = useState<ZakatDraft>(() => emptyZakatDraft(kind))
  useEffect(() => { if (q.data) setDraft(draftFromCard(q.data)) }, [q.data])
  const save = useMutation({
    mutationFn: () => wwApi.saveZakatCard(toCardSave(draft, kind, holdingId)),
    onSuccess: (c) => qc.setQueryData(key, c),
  })
  return (
    <details className="border-t border-slate-100 pt-2" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary className="cursor-pointer text-xs text-slate-600">Zakat details (only you see this)</summary>
      {open && q.isSuccess && <>
        <ZakatCardFields kind={kind} value={draft} onChange={setDraft} />
        <div className="flex items-center justify-end gap-2 mt-2">
          {save.isSuccess && <span className="text-xs text-emerald-700" role="status">Saved</span>}
          <button type="button" disabled={save.isPending} onClick={() => save.mutate()}
            className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg">Save Zakat details</button>
        </div>
        {save.isError && <p className="text-xs text-rose-700" role="alert">{errorText(save.error, 'Could not save your Zakat details. Try again.')}</p>}
      </>}
      {open && q.isError && <p className="text-xs text-rose-700 mt-2" role="alert">Could not load your Zakat details.</p>}
    </details>
  )
}
