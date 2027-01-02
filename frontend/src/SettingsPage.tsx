import {useState,type MouseEvent} from 'react'
import {Check,FolderOpen,Palette,HelpCircle,Link2,RefreshCw,Sparkles} from 'lucide-react'
import {Button} from '@/components/ui/button'
import {Switch} from '@/components/ui/switch'
import {StoragePage} from './StoragePage'
import {ThemeToggleIcon} from './ThemeToggleIcon'
import {AiAccessSettings} from './AiAccessSettings'

type Props={state:any;changingAppearance:boolean;onTheme:(event:MouseEvent<HTMLButtonElement>)=>void;
  onAccent:(id:string)=>void;onAction:(action:string)=>void;onConnect:()=>void;
  onImport:()=>void;onDemo:()=>void;onTutorial:()=>void;onSettings:(patch:Record<string,boolean>)=>Promise<void>;onOneClickSetup:()=>Promise<any>;onStorageChanged:()=>Promise<any>;onError:(error:any)=>void}

export function SettingsPage({state,changingAppearance,onTheme,onAccent,onAction,onConnect,onImport,onDemo,onTutorial,onSettings,onOneClickSetup,onStorageChanged,onError}:Props){
  const [saving,setSaving]=useState<string|null>(null)
  const [setupBusy,setSetupBusy]=useState(false)
  const [setupResult,setSetupResult]=useState<any>(null)
  const [setupError,setSetupError]=useState('')
  const toggle=async(key:'auto_refresh_enabled'|'auto_start_enabled',value:boolean)=>{
    if(saving)return
    setSaving(key)
    try{await onSettings({[key]:value})}finally{setSaving(null)}
  }
  const runOneClick=async()=>{
    if(setupBusy)return
    setSetupBusy(true);setSetupError('')
    try{setSetupResult(await onOneClickSetup())}
    catch(error:any){setSetupError(String(error?.message||error||'配置失败'))}
    finally{setSetupBusy(false)}
  }
  return <div className="page-shell settings-page">
    <header className="page-heading"><h2>设置</h2></header>
    <div className="settings-grid">
      <section className="settings-card">
        <header className="settings-card-heading"><h3><FolderOpen/>导出位置</h3></header>
        <div className="flex flex-wrap items-center gap-3">
          <input className="settings-path flex-1" readOnly aria-label="导出位置" value={state.export_dir}/>
          <Button size="sm" variant="outline" className="rounded-full shrink-0" onClick={()=>onAction('choose_output')}>选择文件夹</Button>
        </div>
      </section>
      <section className="settings-card">
        <header className="settings-card-heading"><h3><Link2/>数据来源</h3></header>
        <div className="flex flex-wrap gap-2">
          <Button className="rounded-full" onClick={onConnect}>连接微信</Button>
          <Button variant="outline" className="rounded-full" onClick={onImport}>打开已有备份</Button>
          <Button variant="ghost" className="rounded-full" onClick={onDemo}>{state.library?.demo?'返回':'演示模式'}</Button>
        </div>
      </section>
      <section className="settings-card">
        <header className="settings-card-heading"><h3><Sparkles/>一键配置</h3></header>
        <p className="mb-3 text-sm leading-relaxed text-muted-foreground">自动开启开机自启与后台刷新，并把 Codex 的 MCP 服务写入 <code>%USERPROFILE%\.codex\config.toml</code>，指向本程序附带的 MoectMCP.exe。可重复执行。</p>
        <Button className="rounded-full" disabled={setupBusy} onClick={()=>void runOneClick()}>{setupBusy?'正在配置…':'一键配置 Codex 与开机自启'}</Button>
        {setupResult&&<p role="status" className="mt-3 text-xs text-emerald-600">已配置开机自启，并写入 Codex 配置：{setupResult.codex?.config}</p>}
        {setupError&&<p role="alert" className="mt-3 text-xs text-red-600">{setupError}</p>}
      </section>
      <section className="settings-card appearance-card">
        <header className="settings-card-heading"><h3><Palette/>外观</h3>
          <Button variant="ghost" size="sm" className="rounded-full gap-2 shrink-0" disabled={changingAppearance} aria-busy={changingAppearance} onClick={onTheme}>
            <ThemeToggleIcon dark={state.theme==='dark'}/>{state.theme==='dark'?'切换到浅色':'切换到深色'}
          </Button>
        </header>
        <div className="accent-grid">{state.accents?.map((item:any)=><button key={item.id} type="button" disabled={changingAppearance} onClick={()=>onAccent(item.id)} aria-pressed={state.accent===item.id} className="accent-choice">
          <span className="accent-swatch" style={{backgroundColor:item.color}}>{state.accent===item.id&&<Check className="w-3.5 h-3.5"/>}</span><span>{item.name}</span>
        </button>)}</div>
      </section>
      <StoragePage state={state} onChanged={onStorageChanged} onError={onError}/>
      <section className="settings-card">
        <header className="settings-card-heading"><h3><RefreshCw/>后台刷新</h3></header>
        <div className="space-y-1">
          <div className="flex items-center justify-between gap-5 py-2">
            <div className="min-w-0">
              <div id="auto-refresh-label" className="text-[13px] font-medium">每分钟自动刷新微信记录</div>
              <p className="mt-1 text-[12px] leading-relaxed text-muted-foreground">微信已登录时在后台整理最新聊天快照；本机数据没有变化时不会重复解密。</p>
            </div>
            <Switch aria-labelledby="auto-refresh-label" checked={state.auto_refresh_enabled===true} disabled={saving!==null} onCheckedChange={checked=>void toggle('auto_refresh_enabled',checked)}/>
          </div>
          <div className="flex items-center justify-between gap-5 border-t border-border/50 py-2">
            <div className="min-w-0">
              <div id="auto-start-label" className="text-[13px] font-medium">开机自启并驻留后台</div>
              <p className="mt-1 text-[12px] leading-relaxed text-muted-foreground">登录 Windows 后自动在托盘运行，不打开窗口；关闭主窗口会收起到托盘，可在托盘菜单退出。</p>
            </div>
            <Switch aria-labelledby="auto-start-label" checked={state.auto_start_enabled===true} disabled={saving!==null} onCheckedChange={checked=>void toggle('auto_start_enabled',checked)}/>
          </div>
        </div>
      </section>
      <AiAccessSettings state={state} onChanged={onStorageChanged} onError={onError}/>
      <section className="settings-card settings-help">
        <header className="settings-card-heading"><h3><HelpCircle/>使用帮助</h3></header>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" className="rounded-full" onClick={onTutorial}>重新播放入门教程</Button>
          <Button variant="outline" className="rounded-full" onClick={()=>onAction('choose_diagnostics')}>导出诊断信息</Button>
        </div>
      </section>
    </div>
  </div>
}
