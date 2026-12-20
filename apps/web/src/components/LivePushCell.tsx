import {ChevronDown, UploadCloud} from 'lucide-react'

export type LiveTarget = {
  key:string; label:string; path:string|null; category:string; enabled:boolean;
  note:string; live:{page_id:number;version:number}|null
}
type Props={
  pageId:number; pageTitle:string; category:string;
  targets:LiveTarget[]; selected:string; loading:boolean; canPush:boolean;
  onSelect:(value:string)=>void; onPush:(key:string)=>void
}

export default function LivePushCell({pageId,pageTitle,category,targets,selected,
  loading,canPush,onSelect,onPush}:Props){
  // Newly created pages publish only to their own URL. Never expose another
  // draft page as a destination, or offer unrelated static targets to it.
  const personal=targets.filter(item=>item.key==='page:'+pageId)
  const available=personal.length?personal.filter(item=>item.enabled):
    targets.filter(item=>item.enabled&&item.category===category&&!item.key.startsWith('page:'))
  const current=available.find(item=>item.key===selected) || available[0]
  const other=personal.length?[]:
    targets.filter(item=>!available.includes(item)&&!item.key.startsWith('page:'))
  const effective=current?.key||''
  return <div className="we-push-cell" data-page-id={pageId}>
    <div className="we-push-select-wrap">
      <select aria-label={'Live destination for '+pageTitle}
        value={effective} disabled={loading||!available.length||!canPush}
        onChange={event=>onSelect(event.target.value)}>
        {available.length>0
          ?<optgroup label="Available live pages">
            {available.map(item=><option value={item.key} key={item.key}>{item.label}</option>)}
          </optgroup>
          :<option value="">No live destination</option>}
        {!!other.length&&<optgroup label="Other solutions (not linked)">
          {other.map(item=><option key={item.key} value={item.key} disabled
            title={item.note||'A different page template is required'}>{item.label}</option>)}
        </optgroup>}
      </select>
      <ChevronDown size={14} aria-hidden="true"/>
    </div>
    <button className="we-push-button" type="button"
      aria-label={'Push '+pageTitle+' to live website'}
      title={!canPush?'Admin only':!available.length?'Create a dedicated live route first':'Push this saved page to the public website'}
      disabled={loading||!canPush||!effective}
      onClick={()=>onPush(effective)}>
      <UploadCloud size={14} aria-hidden="true"/><span>{loading?'Pushing…':'Push live'}</span>
    </button>
  </div>
}
