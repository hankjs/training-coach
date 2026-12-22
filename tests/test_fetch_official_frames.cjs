const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {createHash} = require('node:crypto');
const {done, cooldown, roster, fetchOne, run} = require('../tools/fetch_official_frames.cjs');
function root(t) {
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'sf6-official-'));
  t.after(()=>fs.rmSync(dir,{recursive:true}));
  return dir;
}
test('all roster aliases are unique',()=>{
  assert.equal(roster.length,require('../tools/training_roster.json').characters.length);
  assert.equal(new Set(roster).size,roster.length);
  for (const s of ['vega_mbison','gouki_akuma','ryu']) assert.ok(roster.includes(s));
});
test('requires matching hashes on both styles and the right source', t=>{
  const dir=root(t);
  const info={url:'https://www.streetfighter.com/6/zh-hans/character/ryu/frame'};
  for(const s of ['classic','modern']){
    fs.mkdirSync(path.join(dir,s));
    fs.writeFileSync(path.join(dir,s,'ryu.html'),s);
    info[s]=createHash('sha256').update(s).digest('hex');
  }
  const file=path.join(dir,'ryu.json');
  assert.ok(!done(dir,'ryu'));
  fs.writeFileSync(file,JSON.stringify(info));
  assert.ok(done(dir,'ryu'));
  fs.writeFileSync(file,JSON.stringify({...info,url:info.url.replace('ryu','ken')}));
  assert.ok(!done(dir,'ryu'));
  fs.writeFileSync(file,JSON.stringify(info));
  fs.writeFileSync(path.join(dir,'modern','ryu.html'),'classic');
  assert.ok(!done(dir,'ryu'));
});
test('concurrent instance never touches lock',async t=>{
  const dir=root(t), file=path.join(dir,'.running');
  fs.writeFileSync(file,'123');
  await assert.rejects(run(dir),/PID/);
  assert.equal(fs.readFileSync(file,'utf8'),'123');
});
test('retry-after supports seconds and date',()=>{
  assert.equal(cooldown('120',5000),125000);
  assert.equal(cooldown(new Date(150000).toUTCString(),5000),150000);
  assert.equal(cooldown(undefined,5000),65000);
});
for(const code of [403,429,500]) test('HTTP '+code+' stops after one request and persists deadline', async t=>{
  const dir=root(t);
  let count=0;
  const start=Date.now();
  const page={goto:async()=>{count++;return {ok:()=>false,status:()=>code,headers:()=>({'retry-after':'120'})}}};
  await assert.rejects(fetchOne(page,dir,'ryu'),new RegExp('HTTP '+code));
  assert.equal(count,1);
  assert.ok(!done(dir,'ryu'));
  assert.ok(Number(fs.readFileSync(path.join(dir,'.next'))) >= start+(code===500?10000:120000));
});
test('movelist requires icon-preserving format and both payload hashes', t=>{
  const dir=root(t);
  const info={url:'https://www.streetfighter.com/6/zh-hans/character/ryu/movelist'};
  for(const s of ['classic','modern']){
    fs.mkdirSync(path.join(dir,s));
    fs.writeFileSync(path.join(dir,s,'ryu.json'),s);
    info[s]=createHash('sha256').update(s).digest('hex');
  }
  const file=path.join(dir,'ryu.json');
  fs.writeFileSync(file,JSON.stringify(info));
  assert.ok(!done(dir,'ryu',true));
  fs.writeFileSync(file,JSON.stringify({...info,format:2}));
  assert.ok(done(dir,'ryu',true));
  fs.writeFileSync(path.join(dir,'modern','ryu.json'),'classic');
  assert.ok(!done(dir,'ryu',true));
});
test('one background page for every pending character, closed once',async t=>{
  const dir=root(t), page={}, seen=[];
  let pages=0,closed=0,launches=0;
  const launch=async opts=>{
    assert.equal(opts.headless,true);
    launches++;
    return {newPage:async()=>{pages++;return page;},close:async()=>{closed++;}};
  };
  await run(dir,true,{launch,collect:async(p,base,slug,commands)=>{
    assert.equal(p,page);assert.ok(commands);seen.push(slug);
  }});
  assert.deepEqual(seen,roster);
  assert.deepEqual([launches,pages,closed],[1,1,1]);
});
