#!/usr/bin/env node
/** Product source tests against an explicit fake API. NEVER production evidence. */
import fs from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {chromium} from 'playwright';
import {readAcceptedBlueprint} from './pr12-cms-blueprint-decode.mjs';
const catalog=JSON.parse(await fs.readFile('migration/editor-catalog-v1.json','utf8'));
const baseline=JSON.parse((await readAcceptedBlueprint()).toString('utf8'));
const uuid=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
const records=baseline.pages.map((p,i)=>({id:uuid(i+1),path:p.path,title:p.h1,h1:p.h1,content_type:catalog.pages[p.path].section==='articles'?'article':'page',status:'draft',owner_approved_at:null,seo_title:p.h1,seo_description:p.seo.seo_description,body_source:'',body_html:null}));
const blocks=new Map(baseline.pages.map((p,i)=>[uuid(i+1),p.blocks.map((b,j)=>({id:i*100+j+1,sort:j,block_id:{id:uuid(1000+i*100+j),...structuredClone(b)}}))]));
const files=Array.from({length:98},(_,i)=>({id:uuid(9000+i),filename_download:'Фотография '+String(i+1).padStart(2,'0')+'.jpg',title:'Фото '+(i+1),type:'image/jpeg',filesize:123456}));
let failSave=false;const writes=[];
const assets=Object.fromEntries(await Promise.all(['app.js','app.css'].map(async name=>[name,await fs.readFile('admin/aeroventa-admin/public_html/assets/'+name,'utf8')])));
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{}),args:['--no-sandbox']});
const page=await browser.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.route('**/*',async route=>{
 const url=new URL(route.request().url());
 if(url.hostname!=='admin.fixture.invalid')return route.fulfill({status:200,contentType:'image/png',body:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j6i8AAAAASUVORK5CYII=','base64')});
 if(url.pathname.startsWith('/assets/')){const name=url.pathname.split('/').at(-1);return route.fulfill({status:200,contentType:name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'image/svg+xml',body:assets[name]||'<svg xmlns="http://www.w3.org/2000/svg" width="120" height="24"/>'});}
 const action=url.searchParams.get('action');
 if(!action)return route.fulfill({contentType:'text/html',body:'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/assets/app.css"><div id="app"></div><script src="/assets/app.js"></script>'});
 let result={};
 if(action==='session')result={authenticated:true,csrf:'fixture'};
 else if(action==='dashboard')result={items:records};
 else if(action==='editor_catalog')result=catalog;
 else if(action==='publisher_status')result={configured:false};
 else if(action==='blocks')result={blocks:blocks.get(url.searchParams.get('id')),editable:true};
 else if(action==='media')result={items:files,count:98,complete:true};
 else if(action==='media_thumb')return route.fulfill({contentType:'image/png',body:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j6i8AAAAASUVORK5CYII=','base64')});
 else if(action==='page_save'){
  const input=route.request().postDataJSON();writes.push(input);
  if(failSave)return route.fulfill({status:409,contentType:'application/json',body:JSON.stringify({error:'Страница изменена другим редактором'})});
  for(const b of input.blocks){const m=blocks.get(input.id).find(m=>m.id===b.map_id);m.block_id.data=b.data;}result={ok:true,message:'Сохранено в фикстуре'};
 }else return route.fulfill({status:404,contentType:'application/json',body:'{"error":"Not mocked"}'});
 await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
});
const report={format:'AEROVENTA_BUILD4_EDITOR_SOURCE_QA_V1',runtime_evidence:false,mocked_api:true,source_files_sha256:Object.fromEntries(Object.entries(assets).map(([name,text])=>[name,createHash('sha256').update(text).digest('hex')])),route_checks:[],checks:[],errors};
function assert(ok,message){if(!ok)throw Error(message);}
try{
 await page.goto('https://admin.fixture.invalid/');await page.getByRole('heading',{name:'Обзор',exact:true}).waitFor();
 assert(!(await page.locator('.sidebar nav').innerText()).includes('undefined'),'Undefined navigation label');
 for(const viewport of [{width:1366,height:768},{width:390,height:844},{width:320,height:740}]){
  await page.setViewportSize(viewport);
  for(const x of records){
   const section=catalog.pages[x.path].section;
   await page.locator('[data-nav="'+section+'"]').click();
   await page.locator('#search').fill(catalog.pages[x.path].name);
   await page.locator('[data-open="'+x.id+'"]').first().click();
   await page.locator('#page-content-form').waitFor();
   assert(await page.locator('[data-editor-key]').count()===catalog.pages[x.path].count,'Field count mismatch '+x.path);
   assert(await page.locator('.semantic-block').count()===catalog.pages[x.path].groups.length,'Group count mismatch '+x.path);
   assert(await page.locator('.page-head h1').innerText()===catalog.pages[x.path].name,'Unstable page name');
   const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
   if(overflow)console.error(JSON.stringify(await page.evaluate(()=>[...document.querySelectorAll('*')].map(e=>({tag:e.tagName,cls:e.className,text:e.textContent?.slice(0,50),right:e.getBoundingClientRect().right,width:e.getBoundingClientRect().width})).filter(e=>e.right>innerWidth+1&&e.width>0).slice(-15)),null,2));
   assert(!overflow,'Horizontal overflow '+viewport.width+' '+x.path);
   report.route_checks.push({route:x.path,width:viewport.width,fields:catalog.pages[x.path].count,groups:catalog.pages[x.path].groups.length,overflow});
  }
 }
 await page.setViewportSize({width:1366,height:768});
 await page.locator('[data-nav="pages"]').click();await page.locator('#search').fill('/about/');await page.locator('[data-open="'+records[0].id+'"]').first().click();await page.locator('#page-content-form').waitFor();
 const text=page.locator('input[data-editor-key]:not([type="hidden"])').first();const original=await text.inputValue();const changed=original+' — новая редакция';await text.fill(changed);
 await page.getByRole('button',{name:'SEO и соцсети',exact:true}).click();await page.getByRole('button',{name:'Содержание',exact:true}).click();assert(await text.inputValue()===changed,'Lost input after tabs');report.checks.push('pending_content_survives_tabs');
 failSave=true;await page.locator('button[form="page-content-form"]').click();await page.getByRole('status').filter({hasText:'другим редактором'}).waitFor();assert(await text.inputValue()===changed,'Lost input after conflict');report.checks.push('conflict_keeps_pending_input');
 failSave=false;await page.locator('button[form="page-content-form"]').click();await page.getByRole('status').filter({hasText:'Сохранено в фикстуре'}).waitFor();assert(await text.inputValue()===changed,'Wrong fixture save readback');assert(writes.length===2,'Unexpected duplicate writes');report.checks.push('one_transaction_request_and_fixture_readback');
 await page.locator('[data-nav="media"]').click();await page.locator('#media-search').waitFor();await page.locator('#media-search').fill('98.jpg');assert(await page.locator('.media-tile').count()===1,'98th file missing');report.checks.push('all_98_files_searchable');
 assert(errors.length===0,'Browser errors '+errors.join(';'));
 console.log(JSON.stringify({source_ui_checks:report.route_checks.length,fields_per_viewport:2342,checks:report.checks,errors},null,2));
}finally{await fs.mkdir('reports',{recursive:true});await fs.writeFile('reports/BUILD4_EDITOR_SOURCE_QA.json',JSON.stringify(report,null,2)+'\n');await browser.close();}
