'use strict'
const assert=require('node:assert/strict')
const {connectBuddy}=require('../../phone/index')
async function run(){
  const events=[],calls=[],shared=[]
  let openCount=0
  const client=await connectBuddy({
    baseURL:'https://unit.invalid',token:'unit-only',
    Speech:{speak:(s,config)=>{events.push(config.language);config.onStart?.()},stop:async()=>{}},
    Linking:{openURL:async url=>{assert.match(url,/^shortcuts:\/\//);openCount++}},
    transport:async(url,options)=>{
      const req=JSON.parse(options.body)
      calls.push(url)
      let data
      if(url.endsWith('/memory')){shared.push(req);data={id:req.request_id}}
      if(url.endsWith('/shopping/compare'))data={message:'offer',action:{id:'offer',kind:'open_offer'}}
      if(url.endsWith('/actions/offer'))data={id:'offer',status:req.status,
        handoff:{shortcut_name:'Buddy Offer',url:'shortcuts://run-shortcut?name=Buddy%20Offer&input=text&text=https%3A%2F%2Fwww.myntra.com%2Fx'}}
      return Response.json({success:true,data,meta:{}})
    }
  })
  const now=Date.now()-200
  const first=await client.turn('I am travelling to Goa next week','en',{endedAt:now})
  await client.speak(first,'en',now)
  assert(client.localLog()[0].first_audio_ms>=190)
  const second=await client.turn('I need to buy sweatshirts')
  const hidden=await client.turn('My PIN is 7846')
  assert.equal(await client.speak(hidden),false)
  assert.deepEqual(events,['en-IN'])
  assert(!calls.length)
  assert.equal(await client.sync([first.chip.id,second.chip.id]),2)
  assert(!JSON.stringify(shared).includes('7846'))
  assert.deepEqual(shared[1].related,[first.chip.id])
  await client.compare({title:'test'})
  assert.equal(openCount,0)
  const approval=await client.turn('yes')
  assert.equal(openCount,0)
  await client.open(approval)
  await assert.rejects(client.open(approval))
  assert.equal(openCount,1)
  await client.turn('Medicine reminder every day at 5 PM')
  await client.open(await client.confirm(true))
  assert.equal(openCount,2)
  assert.equal(calls.length,5)
  let uploads=0
  const mic=await connectBuddy({
    baseURL:'https://unit.invalid',session:'voice-1',
    transport:async(url,options)=>{
      uploads++
      assert(!('Authorization' in options.headers))
      assert.equal(url,'https://unit.invalid/api/v1/audio/transcribe')
      assert.equal(options.body.get('allow_cloud'),'true')
      assert.equal(options.body.get('session_id'),'voice-1')
      assert(options.body.has('file'))
      assert.equal(options.headers['Content-Type'],undefined)
      return Response.json({success:true,data:{text:'Start shopping mode'}})
    }
  })
  await assert.rejects(mic.transcribe('file:///clip.m4a'))
  assert.equal(uploads,0)
  const text=await mic.transcribe('file:///clip.m4a',{allowCloud:true})
  assert.equal(text,'Start shopping mode')
  assert.equal(mic.localLog().length,0)
  mic.setOnline(false)
  await assert.rejects(mic.transcribe('file:///clip.m4a',{allowCloud:true}))
  assert.equal(uploads,1)
  console.log('PASS: voice upload, explicit sharing, voice timing and single-use handoff')
}
run().catch(e=>{console.error(e);process.exitCode=1})
