/** Compact sidebar lock-up; official full-colour logo remains on the light login screen. */
export default function BrandLogo({variant='light'}:{variant?:'light'|'dark'}) {
  return <div className={'we-logo-lockup we-logo-'+variant} aria-label="Workspace by Emlen">
    {variant==='light'
      ?<><span className="we-logo-mark" aria-hidden="true"/><span className="we-logo-wordmark"><strong>workspace</strong><small>BY EMLEN</small></span></>
      :<img className="we-logo-official" src="https://workspacebyemlen.co.uk/assets/img/workspace-by-emlen-d50fe795.png" alt="Workspace by Emlen"/>}
  </div>
}
