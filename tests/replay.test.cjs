const {test}=require('node:test');
const assert=require('node:assert/strict');
const {replayEvents}=require('../web/replay.js');

const sample=(id,t,worker_id='A')=>({id,worker_id,started_at:t,status:'succeeded'});
test('interleave batches by start, preserving microseconds and ignoring delivery order',()=>{
  const later=sample('a','2026-01-01T08:00:00.123901+08:00','B');
  const earlier=sample('z','2026-01-01T00:00:00.123005Z');
  const result=replayEvents([
    {id:'1',params:{priority:'low'},images:[later, sample('c','2026-01-01T00:00:01Z')]},
    {id:'2',params:{priority:'high'},images:[earlier]},
  ]);
  assert.deepEqual(result.map(x=>x.id),['z','a','c']);
  assert.equal(result[1].us-result[0].us,896);
  assert.deepEqual(result.map(x=>x.priority),['high','low','low']);
  assert.deepEqual(result.map(x=>x.worker_id),['A','B','A']);
});
test('retain failures after start, exclude invalid uploads, never invent historical priority',()=>{
  const t='2026-01-01T00:00:00Z';
  const result=replayEvents([{id:'old',images:[
    sample('b',t),{...sample('a',t),status:'failed'},sample('c',null),
    sample('d',t,null),sample('e','invalid')
  ]}]);
  assert.deepEqual(result.map(x=>x.id),['a','b']);
  assert.equal(result[0].status,'failed');
  assert.equal(result[0].priority,'unknown');
  assert.deepEqual(replayEvents([]),[]);
});

test('a single batch can mix priorities and repeated file names',()=>{
  const images=['low','high','normal'].map((priority,index)=>({
    ...sample(String(index),'2026-01-01T00:00:0'+(2-index)+'Z'),
    priority,original_name:'same.png'
  }));
  const result=replayEvents([{id:'batch',params:{priority:'normal'},images}]);
  assert.deepEqual(result.map(x=>x.priority),['normal','high','low']);
});
