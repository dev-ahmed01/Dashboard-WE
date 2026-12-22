import {ShieldCheck} from 'lucide-react'

type Member={id:number;email:string;role:string;active:boolean}
type Props={
  user:{email:string;role:string}
  team:Member[]
  busy:boolean
  teamEmail:string;setTeamEmail:(v:string)=>void
  teamPassword:string;setTeamPassword:(v:string)=>void
  teamRole:'admin'|'editor';setTeamRole:(v:'admin'|'editor')=>void
  action:(fn:()=>Promise<void>)=>Promise<void>
  api:<T>(path:string,options?:RequestInit)=>Promise<T>
  json:(o:unknown)=>string
  notify:(msg:string)=>void
  setTeam:(team:Member[])=>void
}
export default function TeamAccessPanel({user,team,busy,teamEmail,setTeamEmail,teamPassword,setTeamPassword,teamRole,setTeamRole,action,api,json,notify,setTeam}:Props){
  return <><div className="page-top"><div><div className="small-label">ACCOUNT PERMISSIONS</div><h1>Team Access</h1><p>Administrators can invite editors without sharing the main login.</p></div></div>{user.role==='admin'?<><div className="list-table"><div className="list-header"><span>No.</span><span>Email</span><span>Role</span><span>Status</span><span>Access</span></div>{team.map((member,i)=><div className="list-row" key={member.id}><span className="number">{String(i+1).padStart(2,'0')}</span><strong>{member.email}</strong><span>{member.role}</span><span className={`status ${member.active?'published':'draft'}`}>{member.active?'Active':'Disabled'}</span><div className="team-actions"><button className="quiet-action" disabled={busy||member.email===user.email} onClick={()=>action(async()=>{if(!window.confirm(`${member.active?'Disable':'Restore'} access for ${member.email}?`))return;await api(`/api/users/${member.id}/status`,{method:'PATCH',body:json({active:!member.active})});setTeam(await api('/api/users'));notify('Account status updated')})}>{member.active?'Disable':'Enable'}</button><button className="quiet-action" disabled={busy} onClick={()=>action(async()=>{const replacement=window.prompt(`Set a new temporary password (12+ chars) for ${member.email}`);if(!replacement)return;await api(`/api/users/${member.id}/reset-password`,{method:'POST',body:json({new_password:replacement})});notify('Password reset; user must sign in again')})}>Reset password</button></div></div>)}</div><form className="shared-list team-form" onSubmit={e=>{e.preventDefault();action(async()=>{await api('/api/users',{method:'POST',body:json({email:teamEmail,password:teamPassword,role:teamRole})});setTeam(await api('/api/users'));setTeamEmail('');setTeamPassword('');notify('Team account created. Share the initial password securely.')})}}><h2>Create team account</h2><label>Email<input type="email" value={teamEmail} onChange={e=>setTeamEmail(e.target.value)} required/></label><label>Initial password (at least 12 characters)<input type="password" value={teamPassword} onChange={e=>setTeamPassword(e.target.value)} required minLength={12}/></label><label>Role<select value={teamRole} onChange={e=>setTeamRole(e.target.value as 'admin'|'editor')}><option value="editor">Editor — drafts and content</option><option value="admin">Administrator — templates, users, publishing</option></select></label><button className="primary" disabled={busy}>Create account</button></form></>:<div className="locked-section"><ShieldCheck size={28}/><h3>Administrator access required.</h3></div>}</>
}
