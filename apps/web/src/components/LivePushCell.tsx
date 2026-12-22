import {ChevronDown, UploadCloud, CloudOff} from 'lucide-react'

export type LiveTarget = {
  key:string; label:string; path:string|null; category:string; enabled:boolean;
  note:string; live:{page_id:number;version:number}|null
}
type Props={
  pageId:number; pageTitle:string; category:string; sourceUrl?:string|null;
  targets:LiveTarget[]; selected:string; loading:boolean; canPush:boolean;
  onSelect:(value:string)=>void; onPush:(key:string)=>void; onUnpublish:(key:string)=>void
}
const moduleLabels:Record<string,string>={
  'Solution Category':'Category pages','Solution':'Solution pages',
  'Property':'Locations','Legal':'Legal policies'
}
const publicOrigin='https://workspacebyemlen.co.uk'

export default function LivePushCell({pageId,pageTitle,category,sourceUrl,targets,selected,
  loading,canPush,onSelect,onPush,onUnpublish}:Props){
  // A draft can publish to its own CMS-owned URL, or the single static page
  // whose source URL matches its actual approved template. Merely sharing the
  // same category is NOT permission to overwrite another live route.
  const sameModule=targets.filter(t=>t.category===category)
  const owned=sameModule.find(t=>t.enabled&&t.key==='page:'+pageId)
  const matchingStatic=sameModule.find(t=>t.enabled&&!t.key.startsWith('page:')&&
    Boolean(sourceUrl&&t.path&&sourceUrl===publicOrigin+t.path))
  const current=owned||matchingStatic
  const available=sameModule.filter(t=>t.key===current?.key)
  const other=sameModule.filter(t=>t.key!==current?.key)
  const effective=available.find(t=>t.key===selected)?.key||current?.key||''
  const label=moduleLabels[category]||'Live pages'
  // "Live" means this exact page, not just any page, currently occupies the
  // selected destination - a different page owning a shared static slot
  // still shows Push live (to take it over), never a misleading Unpublish.
  const isLiveFromThisPage=current?.live?.page_id===pageId
  return <div className="we-push-cell" data-page-id={pageId}>
    <div className="we-push-select-wrap">
      <select aria-label={label+' destination for '+pageTitle}
        value={effective} disabled={loading||!current||!canPush}
        onChange={event=>onSelect(event.target.value)}>
        {current?<option value={current.key}>{current.label}</option>
          :<option value="">No matching page template</option>}
        {other.length>0&&<optgroup label={label}>
          {other.map(t=><option key={t.key} value={t.key} disabled
            title={'This is a different page. Open its own row to publish it.'}>{t.label}</option>)}
        </optgroup>}
      </select>
      <ChevronDown size={14} aria-hidden="true"/>
    </div>
    {isLiveFromThisPage?
      <button className="we-push-button we-unpublish-button" type="button"
        aria-label={'Unpublish '+pageTitle+' from live website'}
        title={!canPush?'Admin only':'Remove this page from '+current!.path+'. Nothing is deleted.'}
        disabled={loading||!canPush}
        onClick={()=>onUnpublish(effective)}>
        <CloudOff size={14} aria-hidden="true"/><span>{loading?'Unpublishing…':'Unpublish'}</span>
      </button>
      :<button className="we-push-button" type="button"
        aria-label={'Push '+pageTitle+' to live website'}
        title={!canPush?'Admin only':!current?'Use the approved master template for this page before publishing':'Push the saved version to '+current.path}
        disabled={loading||!canPush||!effective||!current}
        onClick={()=>onPush(effective)}>
        <UploadCloud size={14} aria-hidden="true"/><span>{loading?'Pushing…':'Push live'}</span>
      </button>}
  </div>
}
