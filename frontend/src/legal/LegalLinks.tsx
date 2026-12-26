import { FOOTER_DISCLAIMER, PRIVACY_PATH, TERMS_PATH } from './paths'

/** The links and one-line disclaimer under every public page. */
export function LegalLinks() {
  return (
    <>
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
