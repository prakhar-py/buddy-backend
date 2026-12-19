'use strict'
const assert=require('node:assert/strict')
const {connectBuddy}=require('../../phone')
async function run(){
  const saved=new Map(),spoken=[]
  const store={getItem:async key=>saved.get(key),setItem:async(key,value)=>saved.set(key,value)}
  const options={baseURL:'https://example.invalid',session:'chat-a',store,
    Speech:{speak:text=>spoken.push(text),stop:async()=>{}},
    transport:async(url,options)=>{
      if(url.endsWith('/shopping/compare')){
        return Response.json({success:true,meta:{},data:{type:'comparison',message:'Store price is ₹6,999.',
          product:{title:'Runner',price_paise:699900,currency:'INR',price_display:'₹6,999'}}})
      }
      assert(!options.body.includes('Neha'))
      await new Promise(resolve=>setTimeout(resolve,15))
      return Response.json({success:true,meta:{provider:'groq'},data:{message:'Go to a museum.'}})
    }}
  saved.set('buddy.v1.chat-a',JSON.stringify({brain:{facts:{}},chips:[],turns:[],uploaded:[]}))
  const b=await connectBuddy(options)
  let updates=0
  const unsub=b.subscribeHistory(()=>updates++)
  const a=await b.turn('My name is Neha')
  assert.equal(a.messages.length,2)
  assert(Object.isFrozen(a.messages[0]))
  const [second,third]=await Promise.all([
    b.turn('Plan a short trip to Goa','en',{allowReasoning:true}),b.turn('What is my name?')
  ])
  assert.equal(second.messages.length,4)
  assert.equal(third.messages.length,6)
  assert.equal(a.messages.length,2)
  assert.equal(b.history()[3].text,'Go to a museum.')
  assert.match(b.history()[5].text,/Neha/)
  assert.equal(updates,6)
  unsub()
  const price=await b.compare({title:'Runner',price_paise:699900})
  assert.equal(b.history().at(-1).text,'Store price is ₹6,999.')
  assert.equal(b.calendar()[0].chips.at(-1).details.price_display,'₹6,999')
  await b.speak(price,'en')
  await b.speak({reply:'₹6,999.50'},'hi')
  assert.deepEqual(spoken,['Store price is 6999 rupees.','6999 रुपये 50 पैसे'])
  await b.turn('My PIN is 4826')
  await b.turn('What is my PIN?')
  assert.equal(updates,6)
  assert.equal(b.history().length,8)
  assert(!saved.get('buddy.v1.chat-a').includes('4826'))
  const reload=await connectBuddy(options)
  assert.deepEqual(reload.history(),b.history())
  reload.setOnline(false)
  await reload.turn('मेरा नाम क्या है','hi')
  assert.equal(reload.history().length,10)
  assert.equal(new Set(reload.history().map(m=>m.id)).size,10)
  assert.deepEqual((await connectBuddy({...options,session:'chat-b'})).history(),[])
  console.log('PASS: chat ordering, old state, subscriptions, reload, offline history and rupee speech')
}
run().catch(e=>{console.error(e);process.exitCode=1})
