/** A single accessible brand lockup for the sidebar and sign-in screen. */
export default function BrandLogo({variant='light'}:{variant?:'light'|'dark'}) {
  return <div className={'we-logo-lockup we-logo-'+variant} aria-label="Workspace by Emlen">
    <span className="we-logo-mark" aria-hidden="true" />
    <span className="we-logo-wordmark"><strong>workspace</strong><small>BY EMLEN</small></span>
  </div>
}
