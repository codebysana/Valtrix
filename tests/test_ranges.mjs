import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
const src=readFileSync(new URL('../dashboard.js',import.meta.url))
const {default:mount}=await import('data:text/javascript;base64,'+src.toString('base64'))
globalThis.window={matchMedia:()=>window,addEventListener(){},removeEventListener(){}}
globalThis.localStorage={getItem:()=>null}
globalThis.location={hash:'#dashboard'}

test('PKT midnight, daily closing prices, listing and change filters',t=>{
  t.mock.method(Date,'now',()=>Date.parse('2026-12-12T19:05:00Z'))
  const root={dataset:{},classList:{toggle(){}},querySelector:()=>({}),querySelectorAll:()=>[]}
  const product={id:1,title:'Item',price_pkr:100,current:100,direct:true,count:1}
  const history=['2026-11-29T18:59Z','2026-11-29T19:00Z','2026-12-06T18:59Z','2026-12-06T19:00Z','2026-12-06T20:00Z']
    .map((scraped_at,i)=>({scraped_at,price_pkr:100+i}))
  const sellers=[{id:3,site:'store',history}]
  const feed=[{product:1,competitor_id:3,title:'Older move',checked:history[2].scraped_at,current:102,previous:101,outcome:'email_accepted'}]
  const data={product,products:[product],sellers,feed,zone:'Asia/Karachi',sites:{},logs:[],alerts:[],brands:[],channels:[['Telegram',true,[]],['Email',true,[]]],archived:[]}
  const app={parentElement:{querySelector:()=>root},data}
  const change=value=>root.onchange({target:{id:'days',value}})
  mount(app)
  assert.match(root.innerHTML,/Data on 3 of 14 days/)
  assert.match(root.innerHTML,/4 observations/)
  assert.match(root.innerHTML,/Older move/)
  change('7')
  assert.match(root.innerHTML,/Data on 1 of 7 days/)
  assert.match(root.innerHTML,/2 observations/)
  assert.doesNotMatch(root.innerHTML,/Older move/)
  assert.equal(root.innerHTML.match(/class="observation"/g).length,1)
  assert.match(root.innerHTML,/Rs. 104/)
  change('30')
  assert.match(root.innerHTML,/5 observations/)
  change('90')
  assert.match(root.innerHTML,/Data on 4 of 90 days/)
  sellers[0].history=history.slice(0,1)
  mount(app)
  change('7')
  assert.match(root.innerHTML,/No listings checked in this period/)
  location.hash='#settings'
  mount(app)
  assert.match(root.innerHTML,/Email fallback/)
  assert.match(root.innerHTML,/Telegram/)
  assert.doesNotMatch(root.innerHTML,/testtelegram|testemail|Verify login|\.env|Bot token|Chat ID/i)
})
