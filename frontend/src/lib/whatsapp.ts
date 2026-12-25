/** Share text for WhatsApp. Invite links are secret and go by email only, so an invite message is a nudge
 * that names the email to look for and the plain site address; nothing in it opens an account. */

export function inviteText(kind: 'member' | 'nominee', email: string, origin: string): string {
  return kind === 'nominee'
    ? `I've added you as my nominee on CountPanda. Look for the email sent to ${email}, then sign in at ${origin}.`
    : `I've added you to our family books on CountPanda. Look for the invite email sent to ${email}, then sign in at ${origin}.`
}

/** Your own referral link is made to be shared. */
export function referralText(link: string): string {
  return `I keep our family money on CountPanda: every currency in one total, free. Join me here: ${link}`
}

export function whatsappUrl(text: string): string {
  return `https://wa.me/?text=${encodeURIComponent(text)}`
}
