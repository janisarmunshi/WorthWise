import { CITY, COMPANY, CONTACT_EMAIL, FOOTER_DISCLAIMER, PRIVACY_PATH, TERMS_PATH } from './paths'

/** Who makes CountPanda, the links and the one-line disclaimer under every public page. The name, city and email
 * match the legal pages and the structured data in seo.ts. */
export function LegalLinks() {
  return (
    <>
      <p>
        {`CountPanda is a ${COMPANY} product, made in ${CITY}, Gujarat, India. ${COMPANY} also makes MarketYantra. Contact: `}
        <a href={`mailto:${CONTACT_EMAIL}`} className="landing-focus-light rounded text-[#F4FBF6] hover:underline">{CONTACT_EMAIL}</a>
      </p>
      <p className="flex flex-wrap gap-x-4 gap-y-1">
        <a href={`${PRIVACY_PATH}/`} className="landing-focus-light rounded text-[#F4FBF6] hover:underline">Privacy notice</a>
        <a href={`${TERMS_PATH}/`} className="landing-focus-light rounded text-[#F4FBF6] hover:underline">Terms of service</a>
      </p>
      <p>{FOOTER_DISCLAIMER}</p>
    </>
  )
}

/** The same two links at the foot of Profile, in the app's own style. */
export function AppLegalLinks() {
  return (
    <p className="text-xs text-slate-500">
      Read the <a href={`${TERMS_PATH}/`} className="underline hover:text-slate-700">Terms of service</a> and the{' '}
      <a href={`${PRIVACY_PATH}/`} className="underline hover:text-slate-700">Privacy notice</a>.
    </p>
  )
}
