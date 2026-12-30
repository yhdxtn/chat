// Run with Node + Playwright and a built ui-qce directory. No native app or network.
const {chromium} = require('playwright')
const assert = require('node:assert/strict')
const path = require('node:path')
const root = path.resolve(process.argv[2] || path.join(__dirname, '../ui-qce'))

async function test() {
  const browser = await chromium.launch({channel: 'msedge', headless: true})
  try {
    const page = await browser.newPage({viewport:{width:1040,height:720}, reducedMotion:'reduce'})
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/*', route => {
      const url = new URL(route.request().url())
      const file = path.resolve(root, '.' + url.pathname)
      if(url.origin !== 'http://127.0.0.1' || !file.startsWith(root + path.sep)) return route.abort()
      return route.fulfill({path:file})
    })
    await page.addInitScript(() => {
      // Drive the existing 1.2 s poll manually. Advance wall time without sleeping.
      const interval = window.setInterval.bind(window)
      window.setInterval = (fn,ms,...args) => {
        if(ms !== 1200) return interval(fn,ms,...args)
        window.tick = fn
        return 10000000
      }
      const clock = Date.now
      window.elapsed = 0
      Date.now = () => clock() + window.elapsed
      const online={configured:false,checking:false,initial_check_done:true,revision:0,error:'',
        has_update:false,unread_count:0,announcements:[],download:{status:'idle'}}
      // Same pywebview bridge contract as test_release125_ui.py, entirely synthetic.
      window.fixture = {version:'1.4.0',theme:'light',accent:'violet',appearance:{},tasks:[],online,
        session_sort:{field:'lastActivity',order:'desc'}, storage_busy:false,
        library:{name:'模拟归档',profile:{},live:false,demo:false,imported_at:'2026-01-01 12:00',data_revision:'a'}}
      window.rows = Array.from({length:80},(_,i)=>({username:'test'+i,display:'测试好友'+i,
        category:'friend',last_time:1700000000-i,avatar_url:'',summary:''}))
      window.calls = []
      window.pywebview = {api:{invoke:async(action,payload={})=>{
        calls.push(action)
        let result = {}
        if(action==='state')result=fixture
        if(action==='sessions'){
          if(window.failRead) throw new Error('synthetic error')
          if(window.hold) await new Promise(resolve=>window.resume=resolve)
          result=rows
        }
        if(action==='tutorial_status')result={seen:true}
        if(action==='startup_reconnect')result={skipped:true}
        if(action==='online_status'||action==='online_check')result=online
        if(action==='settings')result=Object.assign(fixture,payload)
        return {result:structuredClone(result)}
      }}}
    })
    await page.goto('http://127.0.0.1/index.html')
    await page.waitForFunction(()=>window.__ready&&window.tick&&window.__wce.sessions.length===80)
    const poll = ms => page.evaluate(async delta=>{elapsed+=delta;await tick()}, ms)
    const count = () => page.evaluate(()=>calls.filter(c=>c==='sessions').length)
    await poll(65_000)
    assert.equal(await count(),1)
    await page.evaluate(()=>{rows[0].display='测试新会话';__wce.setTab('sessions')})
    await page.getByText('归档时间 2026-01-01 12:00').waitFor()
    await page.getByText('每分钟检查本机归档，不会直接接收微信新消息').waitFor()
    await poll(1200)
    await page.getByText('测试新会话').waitFor()
    assert.equal(await count(),2)
    await page.getByRole('button',{name:'最近活跃',exact:true}).click()
    await page.getByRole('menuitem',{name:'名称',exact:true}).click()
    await page.waitForFunction(()=>fixture.session_sort.field==='name')
    await page.getByRole('menu').waitFor({state:'detached'})
    await page.getByRole('button',{name:'名称',exact:true}).waitFor()
    const input=page.getByPlaceholder('搜索会话名称、备注或 ID...')
    await input.fill('测试')
    await page.evaluate(()=>{
      window.list=document.querySelector('.flex-1.overflow-auto')
      list.scrollTop=180
      window.snapshot=__wce.sessions
    })
    await poll(50_000)
    assert.equal(await count(),2)
    await poll(10_000)
    assert.equal(await count(),3)
    assert(await page.evaluate(()=>snapshot===__wce.sessions))
    await page.evaluate(()=>{fixture.library.data_revision='b';rows[0].display='测试新版'})
    await poll(1200)
    await page.waitForFunction(()=>__wce.sessions[0].display==='测试新版')
    assert.equal(await count(),4)
    assert.equal(await input.inputValue(),'测试')
    assert(await page.getByRole('button',{name:'名称',exact:true}).isVisible())
    assert.equal(await page.evaluate(()=>list.scrollTop),180)
    await page.evaluate(()=>{fixture.library.imported_at='2026-01-01 12:03';fixture.tasks=[{id:'t',status:'running'}]})
    await poll(1200)
    assert.equal(await count(),4)
    await page.evaluate(()=>{fixture.tasks=[];window.hold=true;window.pending=tick()})
    await page.waitForFunction(()=>typeof window.resume==='function')
    await poll(61_000)
    assert.equal(await count(),5)
    await page.evaluate(async()=>{window.hold=false;resume();await pending})
    await page.evaluate(()=>{window.failRead=true})
    await poll(61_000)
    await page.getByText('归档暂时无法读取，稍后自动重试').waitFor()
    await poll(1200)
    assert.equal(await count(),6)
    await page.evaluate(()=>{window.failRead=false})
    await poll(60_000)
    await page.getByText('每分钟检查本机归档，不会直接接收微信新消息').waitFor()
    assert.equal(await count(),7)
    await page.evaluate(()=>{fixture.library=null})
    await poll(61_000)
    assert.equal(await count(),7)
    assert.equal(await page.evaluate(()=>calls.filter(c=>c==='startup_reconnect').length),1)
    assert(!await page.evaluate(()=>calls.some(c=>['connect','reconnect','refresh_assets'].includes(c))))
    assert.deepEqual(errors,[])
    console.log('完成模拟归档检查，覆盖进页、定时、版本和时间变化、滚动、搜索、排序、任务、并发、失败重试和退出。')
  } finally {
    await browser.close()
  }
}
test().catch(error=>{console.error(error);process.exitCode=1})
