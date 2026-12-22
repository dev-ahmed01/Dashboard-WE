/** Reuse the exact public Workspace by Emlen website logo asset. */
export default function BrandLogo({variant='light'}:{variant?:'light'|'dark'}) {
  return <div className={'we-logo-lockup we-logo-'+variant} aria-label="Workspace by Emlen">
    <img className="we-logo-official" src="https://workspacebyemlen.co.uk/assets/img/workspace-by-emlen-d50fe795.png" alt="Workspace by Emlen"/>
  </div>
}
