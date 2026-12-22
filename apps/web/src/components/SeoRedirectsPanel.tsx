import {ArrowUpRight, ChevronRight} from 'lucide-react'

type Redirect={id:number;from_path:string;to_path:string}
type Props={
  user:{email:string;role:string}
  seoStatus:{published:number;indexable:number;noindex:number}|null
  redirects:Redirect[]
  busy:boolean
  redirectFrom:string;setRedirectFrom:(v:string)=>void
  redirectTo:string;setRedirectTo:(v:string)=>void
  action:(fn:()=>Promise<void>)=>Promise<void>
  api:<T>(path:string,options?:RequestInit)=>Promise<T>
  json:(o:unknown)=>string
  notify:(msg:string)=>void
  setRedirects:(redirects:Redirect[])=>void
}
export default function SeoRedirectsPanel({user,seoStatus,redirects,busy,redirectFrom,setRedirectFrom,redirectTo,setRedirectTo,action,api,json,notify,setRedirects}:Props){
  return <><div className="page-top"><div><div className="small-label">SEARCH MANAGEMENT</div><h1>SEO & Redirects</h1><p>Metadata and robots options are edited per page. Redirects are managed here.</p></div></div><div className="stat-grid"><div className="stat"><span>Indexable published pages</span><strong>{seoStatus?.indexable??'—'}</strong></div><div className="stat"><span>Published noindex pages</span><strong>{seoStatus?.noindex??'—'}</strong></div><div className="stat"><span>301 Redirects</span><strong>{redirects.length}</strong></div></div><div className="link-row"><a href="/sitemap.xml" target="_blank" rel="noreferrer">View XML sitemap <ArrowUpRight size={16}/></a><a href="/robots.txt" target="_blank" rel="noreferrer">View robots.txt <ArrowUpRight size={16}/></a></div><div className="redirect-panel"><h2>301 Redirects</h2>{redirects.map(r=><div className="redirect-item" key={r.id}><code>/{r.from_path}/</code><ChevronRight size={16}/><code>/{r.to_path}/</code></div>)}<div className="redirect-form"><input placeholder="Old path (without /)" value={redirectFrom} onChange={e=>setRedirectFrom(e.target.value)}/><input placeholder="New path (without /)" value={redirectTo} onChange={e=>setRedirectTo(e.target.value)}/><button className="primary" disabled={busy||user.role!=='admin'} onClick={()=>action(async()=>{await api('/api/redirects',{method:'POST',body:json({from_path:redirectFrom,to_path:redirectTo})});setRedirects(await api('/api/redirects'));setRedirectFrom('');setRedirectTo('');notify('301 redirect saved')})}>Add redirect</button></div></div></>
}
