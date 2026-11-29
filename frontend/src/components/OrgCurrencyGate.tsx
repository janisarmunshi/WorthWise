import { useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey, useSession } from '@/lib/store'
import { wwApi } from '@/lib/api'
import { CurrencySelect, useCurrencies } from '@/components/CurrencySelect'

/** A new organisation has no currency: its owner picks one before anything else. */
export function OrgCurrencyGate({ children }: { children: ReactNode }) {
  const k = useOrgKey()
  const qc = useQueryClient()
  const isOwner = useSession((s) => s.orgRole) === 'owner'
  useCurrencies() // load decimals before any amount is shown
  const settings = useQuery({ queryKey: k('settings'), queryFn: wwApi.orgSettings })
  const [code, setCode] = useState('')
  const save = useMutation({
    mutationFn: () => wwApi.setBaseCurrency(code),
    onSuccess: () => void qc.invalidateQueries({ queryKey: k('settings') }),
  })

  if (settings.isLoading) return <p className="text-sm text-slate-500">Loading…</p>
  if (!settings.data || settings.data.base_currency) return <>{children}</>

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4 max-w-lg">
      <h2 className="font-semibold mb-1">Choose your organization&apos;s currency</h2>
      <p className="text-sm text-slate-600 mb-3">
        Totals are shown in this currency unless a reader picks another. Each project can keep its own books in a
        different currency.
      </p>
      {isOwner ? (
        <div className="flex gap-2 items-center flex-wrap">
          <CurrencySelect value={code} onChange={setCode} />
          <button
            disabled={!code || save.isPending}
            onClick={() => save.mutate()}
            className="px-3 py-1.5 bg-emerald-600 text-white text-sm rounded-lg disabled:opacity-50"
          >
            {save.isPending ? 'Saving…' : 'Save'}
          </button>
          {save.isError && <p className="text-sm text-rose-600">Could not save the currency.</p>}
        </div>
      ) : (
        <p className="text-sm text-slate-500">The organization owner needs to choose it before you can continue.</p>
      )}
    </div>
  )
}
