export default function({parentElement,data:d,setTriggerValue}) {
  const root=parentElement.querySelector('#app')
  const state=root.ui ||= {page:'Home',still:false,days:14,filter:0}
  const {product:p,sellers,alerts,lowest}=d
  if(state.id!==p?.id){state.id=p?.id;state.filter=0}
  const esc=v=>String(v??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]))
  const money=v=>v==null?'—':'Rs. '+v.toLocaleString('en-US')
  const date=(t,short=false)=>t?new Date(t).toLocaleString('en-GB',{timeZone:d.zone,...(short?{}:{day:'numeric',month:'short',year:'numeric'}),hour:'2-digit',minute:'2-digit',second:'2-digit'})+(short?'':' PKT'):'No observations'
  const link=(url,label)=>/^https:\/\//i.test(url)?`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`:''
  const paths={
    logo:'M2 6 12 2l10 4-10 4z M2 11l10 4 10-4M2 16l10 5 10-5',
    arrow:'M4 12h16m-6-6 6 6-6 6',plus:'M12 4v16M4 12h16',
    refresh:'M20 10a8 8 0 1 0-1 7 M20 4v6h-6',
    bag:'M4 8h16l1 13H3z M8 10V6a4 4 0 0 1 8 0v4',
    chart:'M3 3v18h18M6 15l5-6 4 3 6-8',
    book:'M3 4q5-2 9 1 5-3 9-1v16q-4-2-9 0-5-2-9 0zM12 5v15',
    down:'M6 9l6 6 6-6'
  }
  const icon=k=>`<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[k]}"/></svg>`
  const btn=(key,content,cls='',title='')=>`<button type="button" data-do="${esc(key)}" class="${cls}" ${title?`aria-label="${esc(title)}" title="${esc(title)}"`:''}>${content}</button>`
  const latest=s=>s.history.at(-1)
  const name=s=>esc(s.seller||s.site)
  const rows=sellers.flatMap((s,i)=>s.history.map(h=>({...h,i,time:Date.parse(h.scraped_at)}))).sort((a,b)=>b.time-a.time)
  const last=rows[0]?.scraped_at
  const gap=lowest==null?null:p.price_pkr-lowest
  const position=gap==null?'No in-stock comparison':gap===0?'At the market low':`${money(Math.abs(gap))} ${gap<0?'below':'above'} the market low`
  const stock=h=>h?.in_stock==null?'Stock unknown':h.in_stock?'In stock':'Out of stock'



  const sites=Object.entries(d.sites)
  const logo=btn('Home',icon('logo')+'Valtrix','logo')
  const pages=['Home','Dashboard','Watching','Product','Alerts','History','Market','Settings']
  const route=()=>location.hash==='#alerts'?'Watching':pages.find(k=>'#'+k.toLowerCase()===location.hash)||'Home'
  state.page=route()
  const night=window.matchMedia('(prefers-color-scheme: dark)')
  state.theme=localStorage.getItem('ledger-theme')||'system'
  function theme(){
    root.dataset.theme=state.theme==='system'?(night.matches?'dark':'light'):state.theme
  }
  theme()

  const glyphs={
    audio:'M3 14v-2a9 9 0 0 1 18 0v2M3 14a2 2 0 0 1 2-2h2v9H5a2 2 0 0 1-2-2zM21 14a2 2 0 0 0-2-2h-2v9h2a2 2 0 0 0 2-2z',
    phone:'M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2M10 18h4M11 5h2',
    coffee:'M3 10h14v5a6 6 0 0 1-6 6H9a6 6 0 0 1-6-6zM17 10h1a3 3 0 0 1 0 6h-1M6 3v3m4-3v3m4-3v3',
    brush:'M7 15a3 3 0 0 1 4 4c-2 4-7 2-9 2 3-2 1-5 5-6zM8 14 18 3a2 2 0 0 1 3 3L11 17M13 9l3 3',
    search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
    moon:'M20 15A9 9 0 0 1 9 3a9 9 0 1 0 11 12Z',
    sun:'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
    bell:'M3 18h18l-2-4V9a7 7 0 0 0-14 0v5zM10 21h4',
    close:'M6 6l12 12M6 18 18 6',
    back:'M20 12H4m6-6-6 6 6 6',
    pulse:'M2 12h5l3-8 4 16 3-8h5',
    scope:'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M12 1v5m0 12v5M1 12h5m12 0h5M12 12h.1'
  }
  Object.assign(paths,glyphs)
  function productIcon(q){
    const t=q.title.toLowerCase()
    return icon(/earbud|airbud|headphone/.test(t)?'audio':/phone|galaxy/.test(t)?'phone':/tea pot|coffee/.test(t)?'coffee':/brush/.test(t)?'brush':'bag')
  }
  function header(home){
    const tabs=home?['Home','Dashboard','Watching','Settings']:pages.filter(k=>k!=='Product'&&k!=='Alerts')
    return `<header><div class="wrap bar">${logo}<nav aria-label="Main navigation">${tabs.map(k=>btn(k,k==='Watching'?'Watchlist & alerts':k,state.page===k?'current':'')).join('')}</nav>
      <div class="actions">${btn('search',icon('search')+'<kbd>Ctrl K</kbd>','circle finder','Search products')}
      ${btn('theme',icon(root.dataset.theme==='dark'?'sun':'moon'),'circle','Switch theme')}
      ${home?btn('Dashboard','Dashboard '+icon('arrow'),'pill dark'):btn('Watching',icon('bell')+d.feed.length,'circle','Alerts')+btn('add',icon('plus')+' Add product','pill dark')}</div></div></header>
      <dialog class="searchbox" aria-label="Search products"><div class="row">${icon('search')}<input type="search" id="quick" placeholder="Search products or sites" aria-label="Search products or sites">${btn('close',icon('close'),'circle','Close search')}</div><div class="matches"></div></dialog>`
  }
  function matchProducts(value=''){
    const matches=d.products.filter(q=>[q.title,q.site].join(' ').toLowerCase().includes(value.trim().toLowerCase()))
    root.querySelector('.matches').innerHTML=matches.map(q=>btn('open:'+q.id,productIcon(q)+`<span>${esc(q.title)}</span><b>${money(q.current)}</b>`)).join('')||'<p>No products found.</p>'
  }
  function radar(){
    if(!p)return `<div class="radar blank">${icon('scope')}<h3>Start your watchlist</h3>${btn('add','Add a product','pill orange')}</div>`
    const i=d.products.findIndex(q=>q.id===p.id)
    const n=d.products.length
    const group=d.products.slice(Math.floor(i/6)*6,Math.floor(i/6)*6+6)
    const nodes=group.map((q,j)=>{
      const angle=Math.PI*(1.25+2*j/group.length)
      return `<div class="orbit" style="left:${50+43*Math.cos(angle)}%;top:${50+43*Math.sin(angle)}%">${btn('pick:'+q.id,productIcon(q),q.id===p.id?'selected':'',q.title+' · '+money(q.current))}</div>`
    }).join('')
    return `<section class="radar" aria-label="Product explorer">
      <div class="radarTop"><span>${icon('scope')} Price radar</span><span>${String(i+1).padStart(2,'0')} / ${String(n).padStart(2,'0')}</span></div>
      <div class="dial"><div class="sweep"></div><div class="ticks"></div>
      <div class="priceCore"><small>${p.direct?'Last seen':'Your price'}</small><strong>${money(p.current)}</strong><span>${p.direct?esc(p.site):'Market low · '+money(lowest)}</span></div>${nodes}</div>
      <div class="radarFoot">${n>1?btn('pick:'+d.products[(i+n-1)%n].id,icon('back'),'circle','Previous product'):''}
      ${btn('Product',`<span>${esc(p.title)}</span><small>${p.state==='paused'?'Paused · ':''}${date(p.checked)}</small>`,'radarTitle','Open '+p.title)}
      ${n>1?btn('pick:'+d.products[(i+1)%n].id,icon('arrow'),'circle','Next product'):''}</div>
    </section>`
  }
  function home(){
    const brands=[...sites.map(([,v])=>[v,'Platform']),...d.brands.map(b=>[b,'Listed brand'])]
    const tape=brands.map(([label,kind])=>`<span><b></b>${esc(label)} <small>${kind}</small></span>`).join('')
    return `<section class="hero wrap"><div class="intro"><div class="eyebrow">${icon('pulse')} Price monitoring agent</div>
      <h1>Your market,<br><i>one clear view.</i></h1>
      <p>Track competitor prices. Understand market movements. Protect your profit.</p>
      <div class="buttons">${btn(p?'Dashboard':'add',(p?'Open dashboard':'Add product')+icon('arrow'),'pill orange')}${btn(p?'Watching':'Settings',p?'View watchlist':'Settings','pill')}</div>
      <div class="facts">${metric('Products',d.products.length)}${metric('Listings',total)}${metric('Price changes',d.feed.length)}</div>
    </div>${radar()}</section>
    <div class="tape"><div><div>${tape}</div><div aria-hidden="true">${tape}</div></div>${btn('ticker',state.still?'▶':'Ⅱ','pause',state.still?'Play brand strip':'Pause brand strip')}</div>${story()}`
  }
  function metric(label,value){return `<div><small>${label}</small><strong>${value}</strong></div>`}

  const tones=()=>root.dataset.theme==='dark'?['#bace91','#ff956b','#efc552','#92b5ed','#db9ed0']:['#526b39','#bf4b21','#aa7818','#3d69ac','#a9497c']
  const tone=i=>tones()[i%tones().length]
  const total=d.products.reduce((n,q)=>n+q.count,0)
  function chooser(){
    return `<select id="product" aria-label="Choose product">${d.products.map(q=>`<option value="${q.id}" ${p.id===q.id?'selected':''}>${esc(q.title)}</option>`).join('')}</select>`
  }

  function tour(){
    const features=[
      ['Keep your competitors in sight','See your approved listings, their latest prices and stock availability in one watchlist.'],
      ['Find the right product matches','Search for the same model across '+sites.map(([,v])=>esc(v)).join(', ')+'. Review matches before adding them to your watchlist.'],
      ['Track every price movement','Compare saved prices by seller and date. Select a point on the chart to see the exact price and time.'],
      ['Compete without losing profit','Enter your cost and minimum margin to see the lowest price you can offer. Pricing rules calculate the amount. AI can explain it.'],
      ['Keep unreliable prices out','The monitor skips missing prices, sold-out items and unusually large jumps before recording a change.']
    ]
    const [,enabled,issues]=d.channels[0]
    const steps=[
      ['Add your product','Paste your listing link and enter your selling price. Add your cost and margin for recommendations.'],
      ['Choose your competitors','Check the suggested matches. Keep the listings that match your model, size or pack.'],
      ['Monitor market prices','Use Check now on your dashboard. The optional daily scheduler runs at '+esc(d.clock)+' PKT when started.'],
      ['Turn price changes into action',enabled&&!issues.length?'Open Watchlist & alerts to see price changes and check whether Telegram accepted the message.':'See price changes in Watchlist & alerts. Review the latest prices before changing yours.']
    ]
    const stats=[
      [d.products.filter(q=>q.state==='active').length,'Active products'],
      [d.products.filter(q=>q.state==='active').reduce((n,q)=>n+q.count,0),'Listings monitored'],
      [d.threshold+'%','Drop for a pricing review'],
      [d.feed.length,'Price changes recorded']
    ]
    const items=d.products.filter(q=>q.direct&&q.checked&&q.current!=null&&q.state==='active')
      .sort((a,b)=>Date.parse(b.checked)-Date.parse(a.checked)).slice(0,3)
    return `<section class="brief">
      <div><div class="eyebrow">Seller tools</div><h2>Price smarter. <i>Stay ahead.</i></h2>
      <p>Make your next pricing move with confidence.</p>
      ${btn('Watching','See your watchlist '+icon('arrow'),'pill')}</div>
      <div class="specs">${features.map(([label,text])=>`<article><h3>${label}</h3><p>${text}</p></article>`).join('')}</div></section>
    <section class="slab process" aria-label="How monitoring works">
      <div><div class="eyebrow">How it works</div><h2>From market data to <i>smarter pricing.</i></h2>
      <p>Four simple steps to stay informed and make better pricing decisions.</p>
      <div class="figures">${stats.map(([n,label])=>`<div><strong>${n}</strong><span>${label}</span></div>`).join('')}</div></div>
      <div class="steps">${steps.map(([title,body],i)=>`<article><small>${String(i+1).padStart(2,'0')} —</small><h3>${title}</h3><p>${body}</p></article>`).join('')}</div></section>
    ${items.length?`<section class="latest"><div class="row"><h2>Latest <i>price checks.</i></h2>${btn('Watching','View all '+icon('arrow'),'under')}</div>
      <div class="quotes">${items.map(q=>`<article><div class="sourceIcon">${productIcon(q)}</div><small>${esc(q.site)}</small><h3>${esc(q.title)}</h3><strong>${money(q.current)}</strong><p>Checked ${date(q.checked)}</p>
      <div class="row">${btn('open:'+q.id,'Price history '+icon('arrow'),'under')}${link(q.url,'View listing')}</div></article>`).join('')}</div></section>`:''}`
  }
  function story(){
    return `<div class="wrap story">${p?`<section class="pulse"><div class="row"><div><div class="eyebrow">Price intelligence</div><h2>Your pricing activity <i>at a glance.</i></h2></div>${chooser()}</div>
    <div class="grid">${chart()}<section class="card"><small>Price comparison · PKR</small><h3>${p.direct?'Since tracking began':'Your market position'}</h3>
    ${bars()}<p>${insight()}</p>${btn('Dashboard','Explore dashboard '+icon('arrow'),'pill')}</section></div></section>`:''}
    ${tour()}<footer class="row">${logo}${btn('Watching','Watchlist & alerts')}${btn('Settings','Settings')}<small>Powered by Olostep</small></footer></div>`
  }
  function bars(){
    const values=[[p.direct?'Starting price':'Your price',p.price_pkr],...sellers.map(s=>[name(s),latest(s)?.price_pkr])]
    const max=Math.max(...values.map(x=>x[1]||0))
    return values.map(([label,n],i)=>`<div class="barline"><div class="row">${label}<b>${money(n)}</b></div><div><span style="width:${100*(n||0)/max}%;background:${i?tone(i-1):'var(--orange)'}"></span></div></div>`).join('')
  }
  function insight(){
    if(p.direct){
      const change=p.current-p.price_pkr
      if(!p.current)return 'Waiting for the first verified price.'
      if(!change)return rows.length===1?'First price saved. Your next check will show whether the price has moved.':'The latest price matches your starting price.'
      return `The price is ${money(Math.abs(change))} ${change>0?'above':'below'} the first recorded price.`
    }
    if(!lowest)return 'No confirmed in-stock price yet.'
    return `Your price is ${gap?position.toLowerCase().replace('rs.','Rs.'):'equal to the lowest in-stock offer'}.`
  }
  function watch(){
    return sellers.map((s,i)=>{
      const h=latest(s),previous=s.history.at(-2),delta=previous&&h.price_pkr-previous.price_pkr
      return `<details class="listing" ${i===0?'open':''}><summary><span class="tile">${icon('bag')}</span><div><b>${name(s)}</b><div class="line">${esc(s.site)} · <b>${money(h?.price_pkr)}</b></div></div><span class="end">${icon('down')}</span></summary>
       <div class="detail"><span class="badge">${stock(h)}</span> ${previous?(delta===0?'Unchanged':(delta>0?'Up ':'Down ')+money(Math.abs(delta))):''}
       <p>${esc(s.title)}</p>${p.direct?'':'<p>Product suggestion · '+money(d.ignored?null:d.suggestion)+'</p>'}${link(s.url,'View listing')} <small>${date(h?.scraped_at)}</small></div></details>`
    }).join('')||'<p>No approved listings yet.</p>'
  }



  // PKT calendar days including today. Use UTC day numbers only as calendar indices.
  const dayIndex=t=>Date.parse(day(t)+'T00:00:00Z')/86400000
  function period(){
    const end=dayIndex(Date.now()), start=end-state.days+1
    const includes=t=>{const n=dayIndex(t);return n>=start&&n<=end}
    const label=n=>new Date(n*86400000).toLocaleDateString('en-GB',{day:'numeric',month:'short',timeZone:'UTC'})
    return {start,end,includes,label}
  }
  function chart(full=false){
    const span=period()
    const sample=full?filtered():rows.filter(r=>(!state.filter||r.i+1===state.filter)&&span.includes(r.time))
    const coverage=new Set(sample.map(r=>day(r.time))).size
    const values=sample.map(r=>r.price_pkr).concat(p.price_pkr)
    const min=Math.min(...values),max=Math.max(...values)
    const step=Math.max(1,Math.ceil((max-min)/4))
    const base=Math.max(0,min-Math.round((step*4-(max-min))/2))
    const first=sample.at(-1)?.time,end=sample[0]?.time
    const x=t=>!full?88+610*(dayIndex(t)-span.start)/(state.days-1):end===first?372:88+610*(t-first)/(end-first)
    const y=v=>216-180*(v-base)/(step*4)
    const marks=Array.from({length:5},(_,i)=>base+i*step).map(v=>`<path d="M80 ${y(v)}H706" stroke="var(--rule)"/><text x="71" y="${y(v)+5}" text-anchor="end">${v.toLocaleString('en-US')}</text>`).join('')
    const label=t=>t==null?'':new Date(t).toLocaleString('en-GB',{timeZone:d.zone,...(day(first)===day(end)?{hour:'2-digit',minute:'2-digit',second:'2-digit'}:{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})})
    const axis=!full?Array.from({length:7},(_,i)=>{const offset=Math.round(i*(state.days-1)/6);return `<text x="${88+610*offset/(state.days-1)}" y="250" text-anchor="middle">${span.label(span.start+offset)}</text>`}).join(""):[...new Set([first,...(end-first>60000?[(first+end)/2]:[]),end])].map(t=>`<text x="${x(t)}" y="250" text-anchor="${end===first?'middle':t===first?'start':t===end?'end':'middle'}">${label(t)}</text>`).join('')
    const lines=sellers.map((s,i)=>{
      const seen=new Set()
      const series=sample.filter(r=>{
        if(r.i!==i)return false
        if(full)return true
        const key=day(r.time)
        if(seen.has(key))return false
        seen.add(key)
        return true
      }).reverse()
      return `<polyline points="${series.map(r=>x(r.time)+','+y(r.price_pkr)).join(' ')}" fill="none" stroke="${tone(i)}" stroke-width="3" stroke-linejoin="round"/>`+series.map(r=>{
        const title=`${name(s)} · ${money(r.price_pkr)} · ${date(r.time)} · ${stock(r)}`
        return `<circle class="observation" tabindex="0" role="img" aria-label="${title}" cx="${x(r.time)}" cy="${y(r.price_pkr)}" r="5" fill="${tone(i)}"><title>${title}</title></circle>`
      }).join('')
    }).join('')
    return `<section class="card trend"><div class="row"><h3>Price history <small>PKR</small></h3>${full?btn('csv','Export CSV','pill'):`<select id="days" aria-label="History range">${[7,14,30,90].map(n=>`<option value="${n}" ${n===state.days?'selected':''}>${n} days</option>`).join('')}</select>`}</div>${full?range():`<p role="status">${span.label(span.start)} – ${span.label(span.end)} PKT · Data on ${coverage} of ${state.days} days · Last price per day</p>`}
    ${sample.length?`<svg class="trendplot" viewBox="0 0 730 270" aria-label="Price observations in Pakistan time">${marks}<path d="M80 ${y(p.price_pkr)}H706" stroke="currentColor" stroke-dasharray="7 6" stroke-opacity=".6"/>${axis}${lines}</svg>`:'<p>No saved prices for this period.</p>'}
    <div class="buttons legend">${btn('filter0','All',!state.filter?'dark':'')}${sellers.map((s,i)=>btn('filter'+(i+1),`<span class="dot" style="background:${tone(i)}"></span>`+name(s),state.filter===i+1?'dark':'')).join('')}</div>
    <div class="chartTip" hidden></div><div class="readout" aria-live="polite">${sample.length} observations · Dashed line shows ${p.direct?'starting':'your current'} price</div></section>`
  }

  function pricing(){
    return `<section class="card green guidance"><small>✦ &nbsp; ${p.direct?'Price insight':'Pricing recommendation'}</small>
    <strong>${money(p.direct?p.current:(d.ignored?null:d.suggestion))}</strong><span class="badge">${p.direct?rows.length===1?'Baseline saved':'Latest price':d.ignored?'Ignored':!d.suggestion?(p.cost_price==null?'Cost needed':'Waiting for stock'):d.suggestion===p.price_pkr?'Hold price':'Review price'}</span>
    <p>${insight()} ${p.direct?'':d.ignored?'':esc(d.reason||(p.cost_price==null?'Add your cost to see a price that protects your margin.':''))}</p>
    <div class="facts">${p.direct?metric('Starting price',money(p.price_pkr))+metric('Checks',rows.length):metric('Min. margin',p.min_margin_pct==null?'—':p.min_margin_pct+'%')+metric('Cost limit',money(d.ceiling))}</div>
    ${p.direct?btn('Watching','Watchlist & alerts '+icon('arrow')):d.suggestion?'<div class="buttons">'+(d.ignored?btn('show:'+p.id,'Restore suggestion'):((d.suggestion!==p.price_pkr?btn('apply:'+p.id,'Apply local price','pill'):'')+btn('ignore:'+p.id,'Ignore')) )+'</div>':btn('edit','Edit pricing '+icon('arrow'))}</section>`
  }
  function dashboard(){
    const span=period()
    const listings=sellers.map((s,i)=>({s,i,history:s.history.filter(h=>span.includes(h.scraped_at))}))
      .filter(({i,history})=>history.length&&(!state.filter||state.filter===i+1))
    const changes=d.feed.filter(r=>r.product===p.id&&span.includes(r.checked)&&(!state.filter||r.competitor_id===sellers[state.filter-1]?.id))
    return `<div class="score">${metric(p.direct?'Latest price':'Your price',money(p.current))}${metric(p.direct?'Starting price':'Lowest in stock',money(p.direct?p.price_pkr:lowest))}${metric(p.direct?'Observations':'Competitors',p.direct?listings.reduce((n,l)=>n+l.history.length,0):listings.length)}${metric('Price changes',changes.length)}</div>
    <div class="grid overview">${chart()}${pricing()}</div>
    <div class="row sectiontitle"><h3>${p.direct?'Tracked listing':'Competitor prices'} · ${state.days} days</h3>${btn('History','Full history '+icon('arrow'),'under')}</div>
    <div class="tablebox"><table><thead><tr><th>Seller</th><th>Website</th><th>Price</th><th>Change</th><th>Stock</th><th>Checked · PKT</th></tr></thead><tbody>${listings.map(({s,i,history})=>{
      const h=history.at(-1),prev=history.at(-2),delta=prev?h.price_pkr-prev.price_pkr:null
      return `<tr><td><span class="dot" style="background:${tone(i)}"></span>${link(s.url,s.seller||s.site)}</td><td>${esc(s.site)}</td><td><b>${money(h?.price_pkr)}</b></td><td>${delta==null?'—':(delta>0?'+':'')+delta}</td><td>${stock(h)}</td><td>${date(h?.scraped_at).replace(' PKT','')}</td></tr>`
    }).join('')||'<tr><td colspan="6">No listings checked in this period.</td></tr>'}</tbody></table></div>
    <div class="row sectiontitle"><h3>Recent changes · ${state.days} days</h3>${btn('Watching','Watchlist & alerts '+icon('arrow'),'under')}</div>${changes.length?events(changes.slice(0,3)):'<p>No price changes in this period.</p>'}`
  }
  const day=t=>new Date(t).toLocaleDateString('sv-SE',{timeZone:d.zone})
  const inRange=t=>(!state.from||day(t)>=state.from)&&(!state.to||day(t)<=state.to)
  const filtered=()=>rows.filter(r=>inRange(r.time)&&(!state.filter||r.i+1===state.filter))
  function range(){
    return `<div class="buttons dates">${['from','to'].map(k=>`<label>${k==='from'?'From':'To'} <input type="date" id="${k}" value="${esc(state[k])}"></label>`).join('')}${btn('clear','Clear dates','under')}</div>`
  }
  function history(){
    const list=filtered()

    const runs=new Map()
    for(const r of d.logs.filter(r=>inRange(r.checked))){
      if(!runs.has(r.checked))runs.set(r.checked,[])
      runs.get(r.checked).push(r)
    }
    return `${chart(true)}
    ${state.page==='History'?`<section class="card"><h3>Monitor runs</h3>${[...runs].map(([t,items])=>`<div class="entry">${date(t)} · ${items.length} checked · ${items.filter(x=>!x.status.startsWith('skipped')).length} saved · ${items.filter(x=>x.status.startsWith('skipped')).length} skipped</div>`).join('')||'<p>No run logs for this period. Earlier observations are listed below.</p>'}</section>
    <section class="card"><h3>Observations</h3>${list.map(r=>`<div class="entry"><b>${name(sellers[r.i])}</b>${money(r.price_pkr)} · ${stock(r)} <small>${date(r.time)}</small></div>`).join('')}</section>`:''}`
  }
  function exportCSV(){
    const lines=[['Product','Seller','Site','Price (PKR)','Stock','Observed (UTC)'],...filtered().map(r=>[p.title,sellers[r.i].seller,sellers[r.i].site,r.price_pkr,stock(r),r.scraped_at])]
    const quote=v=>'"'+String(v??'').replace(/^\s*[=+\-@]/,"'$&").replaceAll('"','""')+'"'
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([lines.map(line=>line.map(quote).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}))
    a.download='price-history.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
  }

  function events(list){
    if(!list.length)return `<div class="quiet">${icon('chart')}<b>No price changes yet</b><p>New prices appear here after a check. The first observation sets the baseline.</p></div>`
    return list.map(r=>`<div class="event"><small>${date(r.checked)}</small><h4>${esc(r.title)}</h4>${name(r)}<div><s>${money(r.previous)}</s> → <b>${money(r.current)}</b> <span class="badge">${r.current<r.previous?'↓':'↑'} ${(100*Math.abs(r.previous-r.current)/r.previous).toFixed(2)}%</span></div>
      <p>${r.outcome==='telegram_accepted'?'Telegram · Accepted':r.outcome==='email_accepted'?'Email · Accepted':r.outcome==='dashboard'?'Dashboard only':r.outcome.endsWith('_accepted')?'Previous channel · Accepted':esc(r.outcome)}${r.suggested?' · Suggested '+money(r.suggested):''}</p></div>`).join('')
  }
  function watching(){
    const changes=d.feed.filter(r=>(!state.which||r.product===Number(state.which))&&inRange(r.checked)&&(!state.channel||r.outcome.startsWith(state.channel)))
    return `<section class="pagelead"><div class="eyebrow">Watchlist & alerts</div><h2>Products & <i>price changes</i></h2><p>${d.products.length} products · ${total} listings · ${d.feed.length} recorded changes</p></section>
    <div class="grid work"><div><div class="row"><h3>Watching</h3><input type="search" aria-label="Filter products" placeholder="Find a product"></div>
    <div id="log">${d.products.map(q=>`<article class="card entry item"><div class="row"><small>${esc(q.site||'Seller product')}</small><span class="badge">${q.state==='paused'?'Paused':q.count?'Watching':'Needs listings'}</span></div><h4>${productIcon(q)} ${esc(q.title)}</h4><strong>${money(q.current)}</strong> <span>${q.direct?'First seen '+money(q.price_pkr):'Market low '+money(q.low)}</span>
    <p>${date(q.checked)}</p><div class="buttons">${btn('open:'+q.id,'View details '+icon('arrow'),'pill dark')}${btn((q.state==='paused'?'resume:':'pause:')+q.id,q.state==='paused'?'Resume':'Pause','pill')}${btn('remove:'+q.id,'Remove','under')}</div></article>`).join('')}</div>
    <p id="empty" hidden>No matching products.</p></div>
    <aside class="feed"><div class="row"><h3>Price alerts</h3>${btn('Settings','Telegram '+icon('arrow'),'under')}</div>
    <div class="buttons"><select id="which" aria-label="Filter by product"><option value="">All products</option>${d.products.map(q=>`<option value="${q.id}" ${Number(state.which)===q.id?'selected':''}>${esc(q.title)}</option>`).join('')}</select>
    <select id="channel" aria-label="Alert channel">${['','telegram','email','dashboard'].map((v,i)=>`<option value="${v}" ${state.channel===v?'selected':''}>${['All channels','Telegram','Email','Dashboard'][i]}</option>`).join('')}</select></div>
    <details><summary>Filter by date ${icon('down')}</summary>${range()}</details>${events(changes)}
    <details><summary>Skipped checks · ${esc(p.title)} ${icon('down')}</summary>${d.logs.filter(r=>r.status.startsWith('skipped')).map(r=>`<p>${name(r)} · ${esc(r.status)} · ${date(r.checked)}</p>`).join('')||'<p>No skipped checks for this product.</p>'}</details></aside></div>`
  }
  function settings(){
    const [[,on,missing],[,mail,issues]]=d.channels
    const status=(enabled,issues)=>!enabled?'Off':issues.length?'Needs attention':'Configured'
    const latestAlert=d.feed.find(r=>['telegram_accepted','email_accepted'].includes(r.outcome))
    return `<section class="pagelead"><div class="eyebrow">Agent settings</div><h2>Notifications & <i>rules</i></h2><p>Follow price changes and manage when your agent reviews a price drop.</p></section>
    <div class="grid work"><div class="card channels"><div class="row"><h3>Price alerts</h3>${btn('Watching','View activity '+icon('arrow'),'under')}</div>
    <div class="setting">Dashboard<b>Always on</b></div>
    <div class="setting">Telegram<b>${status(on,missing)}</b></div>
    <div class="setting">Email fallback<b>${status(mail,issues)}</b></div>
    <p>${on&&!missing.length?'Telegram receives price increases and drops. ':''}${mail&&!issues.length?'If Telegram is unavailable, the agent sends an email.':''}</p>
    <div class="chat"><small>Latest notification</small><div>${latestAlert?events([latestAlert]):'<b>No notifications yet</b><p>Your next price alert will appear here.</p>'}</div></div></div>
    <div><section class="card"><div class="row"><h3>Price rules</h3>${btn('rules','Edit rules','pill')}</div><div class="setting">Repricing threshold<b>${d.threshold}% drop</b></div><div class="setting">Daily time if scheduled<b>${esc(d.clock)} PKT</b></div><div class="setting">Competitor limit<b>${d.cap}</b></div><p>Every verified move appears in the feed. Larger drops also trigger a margin review.</p></section>
    <section class="card"><h3>Agent usage</h3><p>Olostep · ${d.spent} / ${d.budget} estimated credits used</p><progress value="${d.spent}" max="${d.budget}"></progress><p>${d.olostep?'Product search enabled':'Product search unavailable'} · ${d.claude?'AI insights enabled':'Local price rules'}</p>
    <div class="buttons"><select id="style" aria-label="Theme">${['system','light','dark'].map(k=>`<option ${state.theme===k?'selected':''} value="${k}">${k} theme</option>`).join('')}</select>${btn('reload','Reload data','pill')}</div></section>
    ${d.archived.map(q=>`<div class="entry">${esc(q.title)}${btn('restore:'+q.id,'Restore','pill')}</div>`).join('')}</div></div>`
  }
  function content(){
    if(state.page==='Settings')return settings()
    if(!p)return `<h2>Your ledger is empty.</h2><p>Add a product to begin tracking prices.</p>${btn('add','Add product','pill orange')}`
    switch(state.page){
    case 'Watching':return watching()
    case 'Product':return dashboard()+watch()
    case 'History':return history()
    case 'Alerts':return watching()
    case 'Market':return p.direct?`<h2>Direct watch</h2><p>This listing is tracked against its own starting price.</p>${watch()}`:`<div class="row"><h2>Market</h2>${btn('find','Search & review','pill orange')}</div><p>Search uses Olostep credits. Review the estimate before you run it.</p><div class="steps">${sites.map(([site,label])=>{
      const checks=d.logs.filter(r=>r.site===site)
      return `<article class="card"><h3>${esc(label)}</h3><p>${sellers.filter(s=>s.site===site).length} approved</p>${checks.length?Math.round(100*checks.filter(r=>!r.status.startsWith('skipped')).length/checks.length)+'% saved across '+checks.length+' checks':'No check logs yet'}</article>`}).join('')}</div>${watch()}`
    default:return dashboard()
    }
  }
  function render(){
    const front=state.page==='Home'
    root.innerHTML=header(front)+(front?home():`<main class="wrap">
    ${d.notice?`<aside>${d.notice.map(esc).join('<br>')}</aside>`:''}
    ${p&&!['Watching','Settings'].includes(state.page)?`<section class="toolbar"><div>${chooser()}<div class="line">${link(p.url,p.direct?'Tracked listing':'Your listing')} · ${date(last)}</div></div>
    <div class="buttons">${p.direct?'':btn('edit','Edit pricing','pill')}${p.state==='paused'?btn('resume:'+p.id,'Resume tracking','pill'):sellers.length?btn('check',icon('refresh')+' Check now','pill orange'):btn('find','Find competitors','pill orange')}</div></section>`:''}
    ${content()}</main>`)
    root.classList.toggle('still',!!state.still)
    root.querySelector('dialog').onclick=e=>{if(e.target.tagName==='DIALOG')e.target.close()}
    root.querySelectorAll('.observation').forEach(el=>{
      const panel=el.closest('.trend'),tip=panel.querySelector('.chartTip')
      el.onmouseenter=el.onfocus=el.onclick=()=>{
        const point=el.getBoundingClientRect(), box=panel.getBoundingClientRect()
        tip.textContent=el.getAttribute('aria-label')
        tip.hidden=false
        tip.style.left=Math.max(12,Math.min(box.width-tip.offsetWidth-12,point.left-box.left-tip.offsetWidth/2))+'px'
        tip.style.top=(point.top-box.top-tip.offsetHeight-9)+'px'
      }
      el.onmouseleave=el.onblur=()=>tip.hidden=true
    })
  }

  function navigate(k){
    state.page=k
    if(location.hash!=='#'+k.toLowerCase())location.hash=k.toLowerCase()
    render()
    root.scrollIntoView({block:'start'})
  }
  const onRoute=()=>{if(route()!==state.page)navigate(route())}
  window.addEventListener('hashchange',onRoute)
  night.addEventListener('change',theme)
  function showSearch(){
    matchProducts()
    const modal=root.querySelector('dialog')
    modal.querySelector('input').value=''
    modal.showModal()
    modal.querySelector('input').focus()
  }
  function shortcuts(e){
    if(!root.isConnected)return
    if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){
      e.preventDefault()
      if(!root.querySelector('dialog').open)showSearch()
    }
  }
  window.addEventListener('keydown',shortcuts)
  root.onkeydown=e=>{
    if(e.key==='Enter'&&e.target.id==='quick'){
      e.preventDefault()
      root.querySelector('.matches button')?.click()
    }
  }
  root.oninput=e=>{
    if(e.target.id==='quick'){matchProducts(e.target.value);return}
    if(e.target.type!=='search')return
    let count=0
    root.querySelectorAll('#log .entry').forEach(row=>{
      row.hidden=!row.textContent.toLowerCase().includes(e.target.value.toLowerCase())
      if(!row.hidden)count++
    })
    root.querySelector('#empty').hidden=!!count
  }
  function open(id){navigate('Product');if(id!==p?.id)setTriggerValue('action',id)}
  root.onchange=e=>{
    const {id,value}=e.target

    if(id==='product')setTriggerValue('action',Number(value))
    if(id==='days'){state.days=Number(value);render()}
    if(['from','to','channel','which'].includes(id)){state[id]=value;render()}
    if(id==='style'){state.theme=value;localStorage.setItem('ledger-theme',value);theme();render()}
  }
  root.onclick=e=>{
    const key=e.target.closest('[data-do]')?.dataset.do
    if(!key)return

    if(key==='csv'){exportCSV();return}
    if(key.includes(':')){
      const [op,id]=key.split(':')
      if(op==='pick'){
        if(Number(id)!==p?.id)setTriggerValue('action',Number(id))
      }else if(op==='open')open(Number(id))
      else setTriggerValue('action',{op,id:Number(id),token:d.token})
      return
    }
    if(key==='search'){showSearch();return}
    if(key==='close'){root.querySelector('dialog').close();return}
    if(key==='ticker'){
      state.still=!state.still
      const el=e.target.closest('button')
      root.classList.toggle('still',state.still)
      el.textContent=state.still?'▶':'Ⅱ'
      el.title=state.still?'Play brand strip':'Pause brand strip'
      el.setAttribute('aria-label',el.title);return
    }
    if(key==='theme'){state.theme=root.dataset.theme==='dark'?'light':'dark';localStorage.setItem('ledger-theme',state.theme);theme()}
    else if(key==='clear'){state.from=state.to=''}
    else if(key==='skipped'||key==='inbox')state.skip=key==='skipped'

    else if(key.startsWith('filter'))state.filter=Number(key.slice(6))
    else if(['add','edit','find','check','reload','rules'].includes(key)){
      if(key==='add')navigate('Watching')
      setTriggerValue('action',key);return
    } else if(pages.includes(key)){navigate(key);return}
    render()
  }
  render()
  return ()=>{window.removeEventListener('keydown',shortcuts);window.removeEventListener('hashchange',onRoute);night.removeEventListener('change',theme)}

}


















