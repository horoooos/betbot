import {chromium} from 'playwright';
import {createServer} from 'node:http';
import {readFile,mkdir} from 'node:fs/promises';
import {resolve,extname} from 'node:path';
import assert from 'node:assert/strict';
const root=process.cwd(),out=resolve(root,'work/recovery-check');await mkdir(out,{recursive:true});
const source=await readFile(resolve(root,'docs/bot-health.js'),'utf8');
const {cycleHealth}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const now=Date.now(),fresh={updated_at:new Date(now).toISOString(),phase:'completed',exit_code:0};
assert.equal(cycleHealth(fresh,now).state,'ok');
assert.equal(cycleHealth({...fresh,exit_code:124,phase:'failed'},now).state,'failed');
assert.equal(cycleHealth({...fresh,updated_at:new Date(now-21*60000).toISOString()},now).state,'stale');
assert.equal(cycleHealth({},now).state,'unknown');
assert.equal(cycleHealth({...fresh,updated_at:new Date(now+3600000).toISOString()},now).state,'unknown');
const server=createServer(async(req,res)=>{try {
  const file=resolve(root,'.'+decodeURIComponent(new URL(req.url,'http://localhost').pathname));
  if(!file.startsWith(root+'/'))throw new Error('path');
  const data=await readFile(file);res.setHeader('Content-Type',extname(file)==='.js'?'text/javascript':'text/html');res.end(data);
}catch{res.statusCode=404;res.end();}});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const browser=await chromium.launch({headless:true});
try {
 const page=await browser.newPage({viewport:{width:1240,height:900}});
 await page.route('**/fb.js*',r=>r.fulfill({contentType:'text/javascript',body:`
 export const db={};export const ref=(_,p)=>p;export const get=async()=>({val:()=>null});
 export const set=async()=>{};export const remove=async()=>{};
 export const onValue=(_,cb)=>queueMicrotask(()=>cb({val:()=>null,forEach:()=>{},size:0}));
 export const watchOnline=cb=>queueMicrotask(()=>cb(0,[]));export const watchPresence=cb=>queueMicrotask(()=>cb({}));
 export const onUser=cb=>queueMicrotask(()=>cb({uid:'local-qa'},{}));
 export const isAdmin=async()=>true;export const login=()=>{};export const logout=()=>{};`}));
 await page.route('**/main/docs/matches.json',r=>r.fulfill({json:[]}));
 let health=fresh;
 await page.route('**/main/docs/bot-health.json*',r=>r.fulfill({json:health}));
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 for(const [name,value,label] of [['fresh',fresh,'● работает'],['failed',{...fresh,phase:'failed',exit_code:124},'● ошибка цикла'],['stale',{...fresh,updated_at:new Date(now-14*3600000).toISOString()},'● нет обновлений']]) {
  health=value;await page.goto(`http://127.0.0.1:${server.address().port}/docs/admin.html?v=${Date.now()}`);
  await page.locator('#kB').filter({hasText:label}).waitFor();
  await page.locator('#kB').locator('..').screenshot({path:resolve(out,name+'.png')});
  if(name==='fresh')await page.screenshot({path:resolve(out,'admin.png'),fullPage:true});
 }
 assert.deepEqual(errors,[]);console.log('Admin heartbeat: fresh, failed, stale and unavailable states verified');
} finally {await browser.close();server.close();}
