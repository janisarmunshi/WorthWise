import { describe, expect, it } from 'vitest'
import { inviteText, referralText, whatsappUrl } from '@/lib/whatsapp'

const SITE = 'https://worthwise.marketmantra.tech'

describe('WhatsApp share', () => {
  it('nudges a member to the invite email without any secret link', () => {
    const t = inviteText('member', 'a+b@x.com', SITE)
    expect(t).toBe("I've added you to our family books on WorthWise. Look for the invite email sent to a+b@x.com, then sign in at https://worthwise.marketmantra.tech.")
    expect(t).not.toMatch(/token|\?/i)
  })
  it('words a nominee invite as a nomination', () => {
    const t = inviteText('nominee', 'sis@x.com', SITE)
    expect(t).toBe("I've added you as my nominee on WorthWise. Look for the email sent to sis@x.com, then sign in at https://worthwise.marketmantra.tech.")
    expect(t).not.toMatch(/token|\?/i)
  })
  it('shares the personal referral link', () => {
    expect(referralText(`${SITE}/?ref=abc`)).toBe(`I keep our family money on WorthWise: every currency in one total, free. Join me here: ${SITE}/?ref=abc`)
  })
  it('keeps every character through the WhatsApp link', () => {
    const t = 'a+b@x.com & GH₵ 100 ?x=1'
    const url = whatsappUrl(t)
    expect(url.startsWith('https://wa.me/?text=')).toBe(true)
    expect(decodeURIComponent(url.slice('https://wa.me/?text='.length))).toBe(t)
  })
})
