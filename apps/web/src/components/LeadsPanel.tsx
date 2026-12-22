import {useEffect, useState} from 'react'
import {Mail, Phone} from 'lucide-react'

export type Lead={
  id:number;form_key:string;source_path:string;name:string;email:string;phone:string
  message:string;fields:Record<string,string>;status:string;created_at:string
}
type Page={items:Lead[];total:number;page:number;page_size:number}
type Props={
  busy:boolean
  action:(fn:()=>Promise<void>)=>Promise<void>
  api:<T>(path:string,options?:RequestInit)=>Promise<T>
  json:(o:unknown)=>string
  notify:(msg:string)=>void
}
const STATUSES=['new','contacted','qualified','closed'] as const
const PAGE_SIZE=25

export default function LeadsPanel({busy,action,api,json,notify}:Props){
  const [status,setStatus]=useState<string>('')
  const [page,setPage]=useState(1)
  const [data,setData]=useState<Page>({items:[],total:0,page:1,page_size:PAGE_SIZE})
  const [loading,setLoading]=useState(false)

  function load(){
    setLoading(true)
    const params=new URLSearchParams({page:String(page),page_size:String(PAGE_SIZE)})
    if(status)params.set('status',status)
    api<Page>('/api/leads?'+params.toString()).then(setData).finally(()=>setLoading(false))
  }
  useEffect(load,[status,page]) // eslint-disable-line react-hooks/exhaustive-deps

  const totalPages=Math.max(1,Math.ceil(data.total/PAGE_SIZE))

  return <>
    <div className="page-top we-leads-header">
      <h1>Leads</h1>
      <span className="we-leads-summary">{data.total} {data.total===1?'submission':'submissions'}</span>
    </div>
    <div className="we-leads-filters" role="tablist" aria-label="Filter by status">
      <button type="button" role="tab" aria-selected={status===''} className={status===''?'selected':''} onClick={()=>{setStatus('');setPage(1)}}>All</button>
      {STATUSES.map(s=><button key={s} type="button" role="tab" aria-selected={status===s} className={status===s?'selected':''}
        onClick={()=>{setStatus(s);setPage(1)}}>{s[0].toUpperCase()+s.slice(1)}</button>)}
    </div>
    <div className="we-leads-table-scroll"><div className="list-table we-leads-table">
      <div className="list-header"><span>Received</span><span>Contact</span><span>Form</span><span>Message</span><span>Status</span></div>
      {data.items.map(lead=><div className="list-row we-lead-row" key={lead.id}>
        <span className="we-lead-date">{new Date(lead.created_at).toLocaleString()}</span>
        <div className="we-lead-contact">
          <strong>{lead.name||'(no name given)'}</strong>
          {lead.email&&<small><Mail size={12}/> {lead.email}</small>}
          {lead.phone&&<small><Phone size={12}/> {lead.phone}</small>}
          {lead.source_path&&<small className="we-lead-source">from {lead.source_path}</small>}
        </div>
        <span>{lead.form_key}</span>
        <span className="we-lead-message">{lead.message||'—'}</span>
        <select value={lead.status} disabled={busy}
          onChange={e=>action(async()=>{
            await api(`/api/leads/${lead.id}`,{method:'PATCH',body:json({status:e.target.value})})
            notify('Lead status updated')
            load()
          })}>
          {lead.status==='spam'&&<option value="spam" disabled>Spam (legacy)</option>}
          {STATUSES.map(s=><option key={s} value={s}>{s[0].toUpperCase()+s.slice(1)}</option>)}
        </select>
      </div>)}
      {!loading&&!data.items.length&&<div className="empty">No leads {status?`with status "${status}"`:'yet'}.</div>}
    </div>
    </div>
    {totalPages>1&&<div className="we-leads-pagination">
      <button type="button" className="outline compact" disabled={page<=1} onClick={()=>setPage(p=>p-1)}>Previous</button>
      <span>Page {page} of {totalPages}</span>
      <button type="button" className="outline compact" disabled={page>=totalPages} onClick={()=>setPage(p=>p+1)}>Next</button>
    </div>}
  </>
}
