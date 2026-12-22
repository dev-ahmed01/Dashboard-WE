import {useEffect, useState} from 'react'
import {CheckCircle2, AlertTriangle, Circle} from 'lucide-react'

type RouteEntry={
  key:string;label:string;path:string|null;category:string;enabled:boolean;note:string
  live:{page_id:number|null;version:number|null}|null
  preview?:{version:number;status:string}|null
  needs_push?:boolean
}
type PreviewOnlyPage={id:number;title:string;slug:string;published_version:number;reason:string}
type Status={routes:RouteEntry[];preview_only_pages:PreviewOnlyPage[]}
type Props={
  api:<T>(path:string,options?:RequestInit)=>Promise<T>
}

function StatusBadge({entry}:{entry:RouteEntry}){
  if(entry.needs_push)return <span className="we-publish-badge we-publish-stale"><AlertTriangle size={13}/> Preview has unpushed changes</span>
  if(entry.live)return <span className="we-publish-badge we-publish-live"><CheckCircle2 size={13}/> Live {entry.live.version!=null?`· v${entry.live.version}`:''}</span>
  if(entry.path)return <span className="we-publish-badge we-publish-pending"><Circle size={13}/> Not pushed live</span>
  return <span className="we-publish-badge we-publish-pending"><Circle size={13}/> No dedicated route</span>
}

export default function PublishingPanel({api}:Props){
  const [data,setData]=useState<Status|null>(null)
  const [loading,setLoading]=useState(true)

  useEffect(()=>{
    setLoading(true)
    api<Status>('/api/publishing/status').then(setData).finally(()=>setLoading(false))
  },[]) // eslint-disable-line react-hooks/exhaustive-deps

  const routes=data?.routes||[]
  const needsPush=routes.filter(r=>r.needs_push)
  const previewOnly=data?.preview_only_pages||[]

  return <>
    <div className="page-top">
      <div><div className="small-label">SITE TOOLS</div><h1>Publishing</h1>
      <p>Where every known route stands across the fixed solution catalogue, CMS-published pages, and the real, live website.</p></div>
    </div>
    {!loading&&!!needsPush.length&&<div className="we-publish-callout">
      <AlertTriangle size={16}/> {needsPush.length} route{needsPush.length===1?'':'s'} {needsPush.length===1?'has':'have'} published preview changes that were never pushed live.
    </div>}
    <div className="list-table we-publish-table">
      <div className="list-header"><span>Route</span><span>Category</span><span>Preview</span><span>Status</span></div>
      {routes.map(entry=><div className="list-row we-publish-row" key={entry.key}>
        <div className="we-publish-name">
          <strong>{entry.label}</strong>
          <small>{entry.path||entry.note||'No dedicated destination yet'}</small>
        </div>
        <span>{entry.category}</span>
        <span>{entry.preview?`v${entry.preview.version} (${entry.preview.status})`:'—'}</span>
        <StatusBadge entry={entry}/>
      </div>)}
      {!loading&&!routes.length&&<div className="empty">No publishable routes yet.</div>}
    </div>
    {!!previewOnly.length&&<>
      <h2 className="we-publish-subheading">Published to local preview only</h2>
      <p className="we-publish-subnote">These pages were published (available at their own preview URL for review) but have no live route at all — expected for reference and template-library pages, not a defect.</p>
      <div className="list-table we-publish-table we-publish-preview-only">
        <div className="list-header"><span>Page</span><span>Preview version</span><span>Why it's preview-only</span></div>
        {previewOnly.map(p=><div className="list-row we-publish-row" key={p.id}>
          <span>{p.title}</span>
          <span>v{p.published_version}</span>
          <span>{p.reason}</span>
        </div>)}
      </div>
    </>}
  </>
}
