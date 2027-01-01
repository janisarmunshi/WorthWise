import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { wwApi, type NotificationSettingsUpdate } from '@/lib/api'
import { errorText } from '@/lib/errors'
import { useSession } from '@/lib/store'
import { TimeZoneSetting } from '@/components/TimeZoneSetting'

/** To-do and subscription alerts the day before, by email and (once agreed) WhatsApp. Your own settings,
 * the same in every organization. WhatsApp controls appear only while CountPanda can send WhatsApp. */
export function NotificationSettings() {
  const viewing = useSession((s) => s.viewingAs)
  const sub = useSession((s) => s.claims?.sub)
  const KEY = ['my-notifications', sub]
  const qc = useQueryClient()
  const q = useQuery({ queryKey: KEY, queryFn: wwApi.myNotifications, enabled: !viewing })
  const me = useQuery({ queryKey: ['me', sub], queryFn: wwApi.me, enabled: !viewing })
  const [number, setNumber] = useState('')
  const [touched, setTouched] = useState(false)
  const save = useMutation({
    mutationFn: (body: NotificationSettingsUpdate) => wwApi.setMyNotifications(body),
    onSuccess: (r) => { qc.setQueryData(KEY, r); setTouched(false) },
  })
  const saved = q.data?.whatsapp_number ?? null
  useEffect(() => {
    if (!touched) setNumber(saved ?? me.data?.phone ?? '')
  }, [saved, me.data?.phone, touched])
  if (viewing || !q.data) return null
  const s = q.data
  const input = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white'
  return (
    <>
    <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2" aria-label="To-do alerts">
      <h2 className="font-semibold">To-do alerts</h2>
      <p className="text-xs text-slate-500">The day before a to-do&apos;s date, its creator and the person it&apos;s for are told.</p>
      <label className="text-sm flex items-center gap-2">
        <input type="checkbox" aria-label="Email me" checked={s.todo_alert_email}
          onChange={(e) => save.mutate({ todo_alert_email: e.target.checked })} />
        Email me
      </label>
      <label className="text-sm flex items-center gap-2">
        <input type="checkbox" aria-label="Show to-do alerts in the bell" checked={s.todo_alert_inapp}
          onChange={(e) => save.mutate({ todo_alert_inapp: e.target.checked })} />
        Show in the bell
      </label>
      {s.whatsapp_available && (
        <div className="space-y-2 pt-1">
          <label className="text-sm flex flex-wrap items-center gap-2">
            WhatsApp number
            <input aria-label="WhatsApp number" className={input} inputMode="tel" placeholder="+91 98765 43210" value={number}
              onChange={(e) => { setTouched(true); setNumber(e.target.value) }} />
            <button type="button" className="text-sm px-3 py-1.5 rounded-lg border border-slate-300"
              onClick={() => save.mutate({ whatsapp_number: number.trim() || null })}>Save number</button>
          </label>
          <label className="text-sm flex items-center gap-2">
            <input type="checkbox" aria-label="Send me notifications on WhatsApp" checked={s.whatsapp_opt_in} disabled={!saved}
              onChange={(e) => save.mutate({ whatsapp_opt_in: e.target.checked })} />
            Send me notifications on WhatsApp
          </label>
          <label className="text-sm flex items-center gap-2">
            <input type="checkbox" aria-label="WhatsApp me" checked={s.todo_alert_whatsapp && s.whatsapp_opt_in} disabled={!s.whatsapp_opt_in}
              onChange={(e) => save.mutate({ todo_alert_whatsapp: e.target.checked })} />
            WhatsApp me
          </label>
          {saved && !s.whatsapp_opt_in && <p className="text-xs text-slate-500">Tick &quot;Send me notifications on WhatsApp&quot; to agree; a new number needs it again.</p>}
        </div>
      )}
      {save.isError && <p className="text-xs text-rose-700" role="alert">{errorText(save.error, 'Could not save. Try again.')}</p>}
      {save.isSuccess && <span className="text-xs text-emerald-700">Saved</span>}
    </section>
    <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2" aria-label="Subscription alerts">
      <h2 className="font-semibold">Subscription alerts</h2>
      <p className="text-xs text-slate-500">The day before a subscription is charged, the person who added it and the person it&apos;s assigned to are told.</p>
      <label className="text-sm flex items-center gap-2">
        <input type="checkbox" aria-label="Email me about subscriptions" checked={s.subscription_alert_email}
          onChange={(e) => save.mutate({ subscription_alert_email: e.target.checked })} />
        Email me
      </label>
      <label className="text-sm flex items-center gap-2">
        <input type="checkbox" aria-label="Show subscription alerts in the bell" checked={s.subscription_alert_inapp}
          onChange={(e) => save.mutate({ subscription_alert_inapp: e.target.checked })} />
        Show in the bell
      </label>
      {s.whatsapp_available && (
        <label className="text-sm flex items-center gap-2">
          <input type="checkbox" aria-label="WhatsApp me about subscriptions" checked={s.subscription_alert_whatsapp && s.whatsapp_opt_in}
            disabled={!s.whatsapp_opt_in} onChange={(e) => save.mutate({ subscription_alert_whatsapp: e.target.checked })} />
          WhatsApp me
        </label>
      )}
    </section>
    <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2" aria-label="Messages from CountPanda">
      <h2 className="font-semibold">Messages from CountPanda</h2>
      <label className="text-sm flex items-center gap-2">
        <input type="checkbox" aria-label="Show offers from CountPanda" checked={s.promo_messages}
          onChange={(e) => save.mutate({ promo_messages: e.target.checked })} />
        Show offers from CountPanda in the bell
      </label>
      <p className="text-xs text-slate-500">Service notices, such as planned downtime, always show.</p>
    </section>
    <TimeZoneSetting />
    </>
  )
}
