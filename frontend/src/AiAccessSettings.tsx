import {useEffect,useMemo,useState} from 'react'
import {Database} from 'lucide-react'
import {Button} from '@/components/ui/button'
import {call} from './native'

type Session={username:string;display?:string;name?:string;category?:string;is_group?:boolean}
type Group={name:string;enabled:boolean;sessions:string[]}
type AiStatus={available:boolean;enabled_sessions?:number;messages?:number}
type Props={state:any;onChanged:()=>Promise<any>;onError:(error:any)=>void}
type SessionKind='all'|'friend'|'group'|'official'

const kindOf=(row:Session):SessionKind=>row.category==='group'||row.is_group||row.username.endsWith('@chatroom')?'group':row.category==='official'?'official':'friend'

export function AiAccessSettings({state,onChanged,onError}:Props){
  const [sessions,setSessions]=useState<Session[]>([])
  const [groups,setGroups]=useState<Group[]>([])
  const [active,setActive]=useState(0)
  const [name,setName]=useState('')
  const [query,setQuery]=useState('')
  const [kind,setKind]=useState<SessionKind>('all')
  const [busy,setBusy]=useState(false)
  const [cloud,setCloud]=useState<AiStatus|null>(null)
  useEffect(()=>{
    let current=true
    const refresh=()=>{void call('ai_status').then((result:AiStatus)=>{if(current)setCloud(result)}).catch(()=>{if(current)setCloud({available:false})})}
    refresh()
    const timer=window.setInterval(refresh,15000)
    return ()=>{current=false;window.clearInterval(timer)}
  },[])
  const savedGroups=JSON.stringify(state.ai_groups||[])
  useEffect(()=>{
    setGroups(JSON.parse(savedGroups))
    setActive(0)
  },[savedGroups,state.library?.data_revision])
  useEffect(()=>{
    if(!state.library?.live){setSessions([]);return}
    let current=true
    void call('sessions').then(rows=>{if(current)setSessions(rows)}).catch(onError)
    return ()=>{current=false}
  },[state.library?.data_revision,state.library?.live,onError])
  const selected=groups[active]
  const visible=useMemo(()=>sessions.filter(row=>{
    if(kind!=='all'&&kindOf(row)!==kind)return false
    const label=row.display||row.name||row.username
    return label.toLocaleLowerCase().includes(query.toLocaleLowerCase())
  }),[sessions,query,kind])
  const counts=useMemo(()=>({all:sessions.length,friend:sessions.filter(row=>kindOf(row)==='friend').length,
    group:sessions.filter(row=>kindOf(row)==='group').length,official:sessions.filter(row=>kindOf(row)==='official').length}),[sessions])
  const update=(index:number,change:Partial<Group>)=>setGroups(current=>current.map((g,i)=>i===index?{...g,...change}:g))
  const add=()=>{
    const trimmed=name.trim()
    if(!trimmed||groups.some(g=>g.name===trimmed))return
    setGroups([...groups,{name:trimmed,enabled:false,sessions:[]}]);setActive(groups.length);setName('')
  }
  const toggle=(id:string)=>{
    if(!selected)return
    const next=new Set(selected.sessions)
    if(next.has(id))next.delete(id);else next.add(id)
    update(active,{sessions:[...next]})
  }
  const save=async()=>{
    setBusy(true)
    try{await call('settings',{ai_groups:groups});await onChanged();setCloud(null)}
    catch(error){onError(error)}
    finally{setBusy(false)}
  }
  return <section className="settings-card col-span-full">
    <header className="settings-card-heading"><h3><Database/>AI 检索会话</h3></header>
    <p className="text-sm text-muted-foreground mb-3">建立分组，选择联系人或群聊，再启用并保存。只有已启用分组中的会话会传到云端 MySQL，AI 检索接口也只返回这些会话。取消选择后会删除该会话的云端副本。新消息在 Moect 重新连接并整理微信后同步。</p>
    <p className="text-sm mb-3" role="status">{cloud===null?'正在检查云端同步状态…':cloud.available?`云端已授权 ${cloud.enabled_sessions??0} 个会话，已保存 ${(cloud.messages??0).toLocaleString()} 条消息。`:'暂时无法读取云端同步状态，请检查网络和本机连接配置。'}</p>
    {!state.library?.live?<p className="text-sm">请先连接真实微信账号。</p>:<>
      <div className="flex flex-wrap gap-2 mb-3">
        {groups.map((group,index)=><Button key={index} size="sm" variant={active===index?'default':'outline'} onClick={()=>setActive(index)}>{group.name} · {group.sessions.length}</Button>)}
      </div>
      <div className="flex flex-wrap gap-2 mb-3">
        <input className="settings-path flex-1" aria-label="新分组名称" placeholder="新分组名称" maxLength={40} value={name} onChange={e=>setName(e.target.value)}/>
        <Button variant="outline" onClick={add} disabled={!name.trim()||groups.length>=20}>新建分组</Button>
      </div>
      {selected&&<>
        <div className="flex flex-wrap gap-2 mb-3">
          <input className="settings-path flex-1" aria-label="分组名称" maxLength={40} value={selected.name} onChange={e=>update(active,{name:e.target.value})}/>
          <Button variant="outline" onClick={()=>{setGroups(groups.filter((_,i)=>i!==active));setActive(0)}}>删除分组</Button>
        </div>
        <label className="flex items-center gap-2 text-sm mb-3"><input type="checkbox" checked={selected.enabled} onChange={e=>update(active,{enabled:e.target.checked})}/>启用“{selected.name}”同步</label>
        <p className="text-xs text-muted-foreground mb-2">本组已选择 {selected.sessions.length} 个会话{selected.enabled?'，保存后开始同步':'，启用后才会同步'}。</p>
        <div className="flex flex-wrap gap-2 mb-2">
          {([['all','全部'],['friend','联系人'],['group','群聊'],['official','公众号']] as const).map(([id,label])=><Button key={id} size="sm" variant={kind===id?'default':'outline'} onClick={()=>setKind(id)}>{label} {counts[id]}</Button>)}
        </div>
        <input className="settings-path w-full mb-2" aria-label="筛选会话" placeholder="搜索联系人或群聊" value={query} onChange={e=>setQuery(e.target.value)}/>
        <div className="max-h-64 overflow-y-auto border rounded-lg p-2">
          {visible.map(row=><label key={row.username} className="flex items-center gap-2 px-2 py-1 text-sm hover:bg-muted/50 rounded">
            <input type="checkbox" checked={selected.sessions.includes(row.username)} onChange={()=>toggle(row.username)}/>
            <span>{row.display||row.name||row.username}</span>
            <span className="ml-auto shrink-0 text-xs text-muted-foreground">{kindOf(row)==='group'?'群聊':kindOf(row)==='official'?'公众号':'联系人'}</span>
          </label>)}
          {visible.length===0&&<p className="text-sm text-muted-foreground p-2">没有匹配的会话</p>}
        </div>
      </>}
      <div className="flex justify-end mt-3"><Button disabled={busy} onClick={()=>void save()}>{busy?'保存中…':'保存 AI 会话选择'}</Button></div>
    </>}
  </section>
}
