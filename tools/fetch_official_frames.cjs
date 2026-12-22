// One public frame page per character. Both control styles share the page.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {setTimeout: delay} = require('node:timers/promises');
const {execFileSync} = require('node:child_process');
const {characters} = require('./training_roster.json');
const aliases = {akuma:'gouki_akuma', mbison:'vega_mbison'};
const roster = characters.map(c => c.name.toLowerCase()).map(n => aliases[n] || n).sort();
const styles = ['classic','modern'];
const sha = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
const urlFor = (slug,commands) => 'https://www.streetfighter.com/6/zh-hans/character/'+slug+(commands?'/movelist':'/frame');
function write(file, content) {
  const tmp = file+'.'+process.pid+'.tmp';
  fs.writeFileSync(tmp, content);
  fs.renameSync(tmp, file);
}
function cooldown(value, now) {
  const deadline = /^\d+$/.test(value) ? now+Number(value)*1000 : Date.parse(value);
  return Math.max(now+60000, deadline || 0);
}
function done(root, slug, commands=false) {
  try {
    const info = JSON.parse(fs.readFileSync(path.join(root,slug+'.json')));
    return (!commands || info.format===2) && info.url === urlFor(slug,commands) && styles.every(s =>
      info[s] === sha(fs.readFileSync(path.join(root,s,slug+(commands?'.json':'.html')))));
  } catch { return false; }
}
async function capture(page, url, style, commands) {
  const tabs = page.locator('ul[class*="frame_movelist_tabs"] li');
  const tab = tabs.nth(styles.indexOf(style));
  await tab.waitFor({state:'visible'});
  if (!(await tab.getAttribute('class') || '').includes('movelist_active')) {
    const cookies = page.getByRole('button',{name:/Use necessary cookies only/i});
    if (await cookies.isVisible()) await cookies.click();
    await tab.click();
  }
  const target = commands ? 'span[class*="movelist_'+style+'__"]' : '#framearea tbody td p[class*="frame_'+style+'__"]';
  await page.locator(target).first().waitFor();
  if (page.url() !== url || !(await tab.getAttribute('class') || '').includes('movelist_active'))
    throw Error('Unexpected page or tab '+page.url());
  if (commands) {
    const rows = await page.evaluate(({style,url})=>{
      if (document.querySelector('meta[property="og:url"]')?.content !== url)
        throw Error('Command list metadata mismatch');
      const rows = [];
      let section;
      const elements = document.querySelectorAll('[class*="movelist_movelist_title__"],[class*="movelist_movelist_command__"]');
      for (const el of elements) {
        if (el.className.includes('movelist_movelist_title__')) {section=el.innerText.trim();continue;}
        const name=el.querySelector('[class*="movelist_arts__"]')?.textContent.trim();
        const cmd=el.querySelector('[class*="movelist_'+style+'__"]');
        if (!cmd || !name || !section) throw Error('Incomplete command row '+name);
        const text=node=>{
          if (node.nodeType===3) return node.nodeValue.replace(/\s+/g,' ');
          if (node.tagName==='IMG') return '['+node.src.split('/').pop()+']';
          if (node.tagName==='BR') return ' ';
          return Array.from(node.childNodes,text).join('');
        };
        const note=el.querySelector('[class*="movelist_skill_text__"]');
        const input=text(cmd).trim();
        if (!input) throw Error('empty input: '+name);
        rows.push({section,name,input,note:note?text(note).trim():''});
      }
      return rows;
    },{style,url});
    if (!rows.length) throw Error('Empty command page');
    return JSON.stringify({style,url,rows},null,2);
  }
  return page.evaluate(() => {
    const doc = document.implementation.createHTMLDocument(document.title);
    const og = document.querySelector('meta[property="og:url"]');
    const canonical = document.querySelector('link[rel="canonical"]');
    if (og?.content !== location.href || !canonical) throw Error('Frame metadata mismatch');
    doc.head.append(og.cloneNode(true),canonical.cloneNode(true));
    for (const selector of ['ul[class*="frame_movelist_tabs"]','p[class*="frame_attention"]','#framearea table']) {
      const item = document.querySelector(selector);
      if (item) doc.body.append(item.cloneNode(true));
    }
    doc.querySelectorAll('script,iframe,style').forEach(el => el.remove());
    return '<!doctype html><meta charset="utf-8">'+doc.head.innerHTML+doc.body.outerHTML;
  });
}
async function fetchOne(page,root,slug,commands=false) {
  const gate = path.join(commands?path.dirname(root):root,'.next');
  const next = fs.existsSync(gate) ? Number(fs.readFileSync(gate)) : 0;
  if (!Number.isSafeInteger(next)) throw Error('Invalid rate limit file');
  const url = urlFor(slug,commands);
  while (Date.now()<next) await delay(Math.min(next-Date.now(),60000));
  const start = Date.now();
  write(gate,String(start+10100));
  console.log(new Date(start).toISOString(),slug);
  const response = await page.goto(url,{waitUntil:'domcontentloaded',timeout:60000});
  if (!response.ok()) {
    if ([403,429].includes(response.status()))
      write(gate,String(cooldown(response.headers()['retry-after'], Date.now())));
    throw Error(url+' HTTP '+response.status());
  }
  const info = {url,started:start};
  if (commands) info.format=2;
  const staged = [];
  for (const style of styles) {
    const html = await capture(page,url,style,commands);
    const file = path.join(root,style,slug+(commands?'.json':'.html'));
    const tmp = path.join(root,'.'+slug+'-'+style+'.tmp');
    write(tmp,html);
    staged.push([tmp,file]);
    info[style]=sha(html);
    if (!commands) execFileSync('python3',['-c',
      'from official_frames import parse_page; import sys; from pathlib import Path; parse_page(Path(sys.argv[1]),expected_slug=sys.argv[2],expected_style=sys.argv[3])',
      path.resolve(tmp),slug,style], {cwd:__dirname});
  }
  for (const [tmp,file] of staged) fs.renameSync(tmp,file);
  write(path.join(root,slug+'.json'),JSON.stringify(info,null,2));
}
async function run(base,commands=false,{launch=opts=>require('playwright-core').chromium.launch(opts),collect=fetchOne}={}) {
  const root = commands?path.join(base,'commands'):base;
  for (const s of styles) fs.mkdirSync(path.join(root,s),{recursive:true});
  const lock = path.join(base,'.running');
  try { fs.writeFileSync(lock,String(process.pid),{flag:'wx'}); }
  catch (err) {
    if (err.code!=='EEXIST') throw err;
    throw Error('Check PID in '+lock+' before removing a stale lock');
  }
  let browser,page;
  try {
    for (const slug of roster) {
      if (done(root,slug,commands)) continue;
      if (!browser) {
        browser = await launch({channel:'chrome',headless:true});
        page = await browser.newPage();
      }
      await collect(page,root,slug,commands);
    }
  } finally {
    try { await browser?.close(); } finally { fs.unlinkSync(lock); }
  }
}
module.exports = {cooldown,done,roster,run,fetchOne};
if (require.main===module) {
  if (process.argv.length!==3 && !(process.argv.length===4 && process.argv[3]==='--commands')) throw Error('Usage: node tools/fetch_official_frames.cjs OUTPUT [--commands]');
  run(path.resolve(process.argv[2]),process.argv[3]==='--commands').catch(err=>{console.error(err.message); process.exitCode=1;});
}
