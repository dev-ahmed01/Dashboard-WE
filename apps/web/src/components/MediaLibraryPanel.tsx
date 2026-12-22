import {Copy} from 'lucide-react'

type MediaItem={id:number;filename:string;alt_text:string;url:string}
type Props={
  media:MediaItem[]
  busy:boolean
  action:(fn:()=>Promise<void>)=>Promise<void>
  api:<T>(path:string,options?:RequestInit)=>Promise<T>
  json:(o:unknown)=>string
  notify:(msg:string)=>void
  setMedia:(media:MediaItem[])=>void
}
export default function MediaLibraryPanel({media,busy,action,api,json,notify,setMedia}:Props){
  return <><div className="page-top"><div><div className="small-label">IMAGE STORAGE</div><h1>Media Library</h1><p>Images are stored outside the application container with their alternative text.</p></div></div><form className="media-upload" onSubmit={e=>{e.preventDefault();const form=new FormData(e.currentTarget);action(async()=>{await api('/api/media',{method:'POST',body:form});setMedia(await api('/api/media'));notify('Image uploaded')})}}><input type="file" name="file" accept="image/jpeg,image/png,image/webp" required/><input type="text" name="alt_text" placeholder="Alt text: what does this image convey?"/><button className="primary" disabled={busy}>Upload image</button></form><div className="media-grid">{media.map(m=><div className="media-card" key={m.id}><img src={m.url} alt={m.alt_text||''}/><strong>{m.filename}</strong><small>{m.alt_text||'Decorative / no alt text set'}</small><button className="quiet-action" onClick={()=>action(async()=>{const value=window.prompt('Edit image alt text (leave blank for decorative images)',m.alt_text);if(value===null)return;await api(`/api/media/${m.id}`,{method:'PATCH',body:json({alt_text:value})});setMedia(await api('/api/media'));notify('Alt text updated')})}>Edit alt text</button><button className="outline compact" onClick={()=>{navigator.clipboard.writeText(location.origin+m.url);notify('Image URL copied')}}>Copy URL <Copy size={14}/></button></div>)}</div></>
}
