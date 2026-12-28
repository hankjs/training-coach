import test from "node:test"
import assert from "node:assert/strict"
import {initial,tick,setup,length,verdict} from './src/spacing.js'
function seq(plan,actions){
 let s=initial(plan)
 for(const [frames,direction,kick] of actions)for(let i=0;i<frames;i++)s=tick(plan,s,direction,kick)
 return s
}
test('8th frame contact, no sliding during startup, three distance outcomes',()=>{
 const p={...setup(0),gap:280,cpu:480}
 for(const [steps,expected] of [[46,'far'],[47,'ok'],[57,'ok'],[58,'near']]){
 const s=seq(p,[[steps,1],[7,1,true]])
 assert.equal(s.done,'');assert.equal(s.x,200+2*steps)
 const end=tick(p,s,1)
 assert.equal(end.done,expected)
 assert.ok(verdict(end).note)
 }
})
test('same route can be retried. All 480 samples accounted for',()=>{
 const p=setup(1)
 const a=seq(p,[[length,0]])
 assert.equal(a.ok+a.near+a.far,length)
 assert.deepEqual(a,seq(p,[[length,0]]))
 assert.equal(a.done,'track')
})
test('opponent only kicks when approached. Retreat, guard and hit are distinct',()=>{
 const p={...setup(2),trigger:180,delay:16,gap:270,cpu:490}
 assert.equal(seq(p,[[300,0]]).triggered,0)
 assert.equal(seq(p,[[44,1],[100,-1]]).done,'')
 for(const [dir,expected] of [[-1,'bait'],[0,'guard'],[1,'hit']]){
 assert.equal(seq(p,[[45,1],[50,dir]]).done,expected)
 }
})
