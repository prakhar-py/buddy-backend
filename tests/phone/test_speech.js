'use strict'
const assert=require('node:assert/strict')
const {connectBuddy}=require('../../phone')
const {isNoise,skipPlayback}=require('../../phone/buddy')
const cases=require('../speech_cases.json')

async function test(){
  for(const [kind,phrases] of Object.entries(cases)){
    for(const text of phrases){
      assert.equal(isNoise(text),kind==='ignore',text)
      assert.equal(skipPlayback(text),kind==='ignore',text)
    }
  }
  const events=[]
  const buddy=await connectBuddy({
    baseURL:'https://unit.invalid',
    transport:async()=>{events.push('network');throw Error('No network expected')},
    Speech:{speak:()=>events.push('speak'),stop:async()=>events.push('stop')}
  })
  const pending=await buddy.turn('Remind me every day at 5 PM')
  assert(pending.action)
  const before=buddy.history()
  for(const text of cases.ignore){
    const response=await buddy.turn(text,'en',{allowReasoning:true})
    assert(response.ignored)
    assert.equal(response.reply,'')
    assert.equal(await buddy.speak(response),false)
    assert.equal(await buddy.speak({reply:text}),false)
  }
  assert.equal(await buddy.speak({reply:'Mmmmmmm, that sounds good.'}),false)
  assert.equal(await buddy.speak({reply:'Do not play this',speak:false}),false)
  assert.deepEqual(events,[])
  assert.equal(buddy.history(),before)
  assert.equal(buddy.localLog().length,1)
  assert.equal((await buddy.turn('haan')).handoff.shortcut_name,'Buddy Daily')
  assert(await buddy.speak({reply:'Shopping mode is on.'}))
  assert.deepEqual(events,['stop','speak'])
  console.log('PASS: noise stays silent, keeps pending actions and never interrupts current speech')
}
test().catch(e=>{console.error(e);process.exitCode=1})
