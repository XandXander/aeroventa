#!/usr/bin/env node
/**
 * AEROVENTA integrated Astro CMS release candidate. READ-ONLY.
 * Only explicit, owner-approved paths may be packaged. The accepted Beget
 * website is authoritative; files from a different source build never replace
 * unrelated live pages. This is NOT a deployment routine.
 */
import {effectivePublicPolicy} from './lib/pr12-public-policy.mjs';
import {cmsBuildJson} from './lib/pr12-cms-build-read.mjs';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile, stat } from 'node:fs/promises';
import path from 'node:path';

const SITE = 'https://aeroventa.ru';
const CMS = 'https://cms.aeroventa.ru';
const dist = path.resolve('apps/web/dist');
const root = path.resolve('release_out/approved-astro');
const digest = data => createHash('sha256').update(data).digest('hex');
const requiredPaths = (process.env.AEROVENTA_INCREMENTAL_PATHS || '').split(',').map(x => x.trim()).filter(Boolean);
const pathOk = p => /^\/(?:[a-z0-9-]+\/)*$/.test(p) && p.length < 220;
const allDifferent = a => new Set(a).size === a.length;
const headers = { Accept: 'application/json', Authorization: 'Bearer ' + (process.env.DIRECTUS_STATIC_TOKEN || '') };

async function get(url, options={}) {
  const r=await fetch(url, {redirect:'error',signal:AbortSignal.timeout(25000),...options});
  if (!r.ok) throw Error('HTTP '+r.status+' '+new URL(url).pathname);
  return r;
}
async function cmsItem(p) {
 const url=new URL('/items/content',CMS);
 url.searchParams.set('fields','id,path,title,h1,content_type,status,owner_approved_at,robots_index,robots_follow,sitemap_include,knowledge_allowed,excerpt,body_html,body_html_safety_status,seo_title,seo_description,hero_file,body_blocks.block_id.id,body_blocks.block_id.block_type,body_blocks.block_id.fact_checked');
 url.searchParams.set('filter[path][_eq]',p);
 url.searchParams.set('limit','2');
 const data=(process.env.AEROVENTA_BUILD_READ_NONCE?await cmsBuildJson(url):await (async()=>{if(process.env.GITHUB_ACTIONS==='true')throw Error('Closed build read is required');return (await get(url,{headers})).json();})()).data;
 if(!Array.isArray(data)||data.length!==1)throw Error('CMS route missing or ambiguous: '+p);
 const item=effectivePublicPolicy(data[0]);
 if(process.env.AEROVENTA_PRIVATE_DRAFT_CANDIDATE==='1'){if(item.status!=='draft'||item.owner_approved_at!==null)throw Error('Private candidate requires an unapproved draft: '+p);}else if(item.status!=='published'||!item.owner_approved_at)throw Error('Route not eligible for public release: '+p);
 if(!item.h1?.trim()||!item.seo_title?.trim())throw Error('Required approved content fields absent: '+p);
 return item;
}
function mergeSitemap(originalXml, selected) {
 if(!originalXml.includes('<urlset')||
    !originalXml.includes('www.sitemaps.org/schemas/sitemap/0.9')||
    !originalXml.trimEnd().endsWith('</urlset>'))
    throw Error('Public sitemap XML is not a recognized sitemap urlset');
 const entries=[...originalXml.matchAll(/<loc>\s*([^<]+?)\s*<\/loc>/g)].map(m=>m[1].trim());
 if(!entries.length||!allDifferent(entries))throw Error('Malformed or duplicate public sitemap loc');
 const existing=new Set(entries);
 let addition='';
 for(const row of selected){
   if(row.sitemap_include===false||effectivePublicPolicy({path:row.route}).sitemap_include===false)continue;
   if(!pathOk(row.route))throw Error('Unsafe selected sitemap route: '+row.route);
   const url=new URL(row.route,SITE).toString();
   if(existing.has(url)){
     if(row.is_new===true)throw Error('New article already indexed in sitemap: '+url);
     continue;
   }
   addition+='<url><loc>'+url+'</loc></url>\n';
   existing.add(url);
 }
 if(!addition)return originalXml;
 const closing=originalXml.lastIndexOf('</urlset>');
 return originalXml.slice(0,closing)+addition+originalXml.slice(closing);
}
function htmlAttr(tag,name){
 const attrs=[...tag.matchAll(/\s([\w-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g)];
 return attrs.find(m=>m[1].toLowerCase()===name)?.slice(2).find(v=>typeof v==='string')||'';
}
function essentialUrls(text){
 return [...text.matchAll(/<(?:script|link)\b[^>]*\b(?:src|href)\s*=\s*["']([^"']+)["']/gi)].map(m=>m[1]);
}
function astroAssetKey(url){
 const match=String(url).match(/^(\/_astro\/)(.+)\.([A-Za-z0-9_-]{8,})\.(css|js)$/);
 return match?match[1]+match[2]+'.'+match[4]:null;
}
function alignAcceptedAssets(liveHtml,candidateHtml){
 const live=essentialUrls(liveHtml);
 const liveByKey=new Map();
 for(const url of live){
  const key=astroAssetKey(url);
  if(!key)continue;
  if(liveByKey.has(key)&&liveByKey.get(key)!==url)throw Error('Ambiguous accepted live asset '+key);
  liveByKey.set(key,url);
 }
 let html=candidateHtml;
 for(const url of essentialUrls(candidateHtml)){
  const key=astroAssetKey(url);
  if(!key)continue;
  const accepted=liveByKey.get(key);
  if(!accepted)throw Error('Candidate asset has no accepted live counterpart: '+url);
  if(accepted!==url)html=html.split(url).join(accepted);
 }
 const next=essentialUrls(html);
 if(next.join('|')!==live.join('|')){
  if([...next].sort().join('|')!==[...live].sort().join('|')||new Set(next).size!==next.length||new Set(live).size!==live.length)
   throw Error('Scripts/styles changed unexpectedly');
  const tagRe=/<(?:script|link)\b[^>]*\b(?:src|href)\s*=\s*["']([^"']+)["'][^>]*>/gi;
  const tags=[];
  html.replace(tagRe,(tag,url)=>{tags.push({tag,url});return tag;});
  if(tags.length!==live.length)throw Error('Scripts/styles changed unexpectedly');
  const byUrl=new Map(tags.map(row=>[row.url,row.tag]));
  const ordered=live.map(url=>{
   const tag=byUrl.get(url);
   if(!tag)throw Error('Accepted live asset missing after alignment: '+url);
   return tag;
  });
  let index=0;
  html=html.replace(tagRe,()=>ordered[index++]);
 }
 const liveSource=(liveHtml.match(/<meta name="aeroventa:source" content="[a-f0-9]{40}">/)||[])[0];
 if(liveSource)html=html.replace(/<meta name="aeroventa:source" content="[a-f0-9]{40}">/,liveSource);
 if(essentialUrls(html).join('|')!==live.join('|'))throw Error('Scripts/styles changed unexpectedly');
 return html;
}
function validateHtml(html,p,item) {
 if(!/<html\b/i.test(html)||!/<\/html>/i.test(html)||!/<main\b/i.test(html))throw Error('Incomplete Astro output: '+p);
 const title=(html.match(/<title[^>]*>([\s\S]*?)<\/title>/i)||[])[1];
 if(!title||!title.trim())throw Error('Missing SEO title: '+p);
 const robotTags=(html.match(/<meta\b[^>]*>/gi)||[]).filter(tag=>htmlAttr(tag,'name').toLowerCase()==='robots');
 const directives=htmlAttr(robotTags[0]||'','content').toLowerCase().split(/[\s,]+/);
 if(robotTags.length!==1||!directives.includes(item.robots_index!==false?'index':'noindex')||!directives.includes('follow')||directives.includes(item.robots_index!==false?'noindex':'index')||directives.some(d=>['nofollow','none'].includes(d)))throw Error('Released document conflicts with approved public index policy: '+p);
 const canonicalTags=(html.match(/<link\b[^>]*>/gi)||[]).filter(tag=>htmlAttr(tag,'rel').toLowerCase().split(/\s+/).includes('canonical'));
 if(canonicalTags.length!==1||htmlAttr(canonicalTags[0],'href')!==new URL(p,SITE).toString())throw Error('Released document is not self-canonical: '+p);
 if(/Implementation fixture|AEROVENTA DRAFT PREVIEW|data-aeroventa-preview/i.test(html))throw Error('Draft/fake content in released page: '+p);
 if(/<script\b[^>]*\bsrc=["']https?:\/\/cms\.aeroventa\.ru/i.test(html))throw Error('Live site must not depend on Directus runtime: '+p);
 if(item.content_type==='article'||item.content_type==='news'){
   if(!html.includes('<article') && !html.includes('article-page'))throw Error('Approved article lacks article template: '+p);
 }
}
async function generate() {
 if(!process.env.DIRECTUS_STATIC_TOKEN)throw Error('Missing read-only CMS token');
 if(requiredPaths.length===0 || requiredPaths.length>15 || !allDifferent(requiredPaths)||requiredPaths.some(p=>!pathOk(p)))throw Error('Explicit 1–15 normalized release paths required');
 const files=[]; await mkdir(root,{recursive:true});
 for(const p of requiredPaths){
   const item=await cmsItem(p);
   const rel=p==='/'?'index.html':p.slice(1)+'index.html';
   const proposedRaw=await readFile(path.resolve(dist,rel));
   let html=proposedRaw.toString('utf8');
   validateHtml(html,p,item);
   const liveUrl=new URL(p,SITE);
   const current=await fetch(liveUrl,{redirect:'error',signal:AbortSignal.timeout(25000),headers:{Accept:'text/html'}});
   if(current.status!==200 && current.status!==404)throw Error('Cannot safely compare public route '+p+': HTTP '+current.status);
   if(current.status===404 && !/^\/blog\/detail\/[a-z0-9-]+\/$/.test(p))throw Error('Only new article routes may be published: '+p);
   const existed=current.status===200;
   if(existed && !String(current.headers.get('content-type')||'').includes('text/html'))throw Error('Public baseline not HTML: '+p);
   if(!existed && (!['article','news'].includes(item.content_type) || !item.body_html || item.body_html_safety_status!=='reviewed_safe'))throw Error('New article needs reviewed, nonempty body before first release: '+p);
   const original=existed?Buffer.from(await current.arrayBuffer()):null;
   if (original) html=alignAcceptedAssets(original.toString('utf8'),html);
   const proposed=Buffer.from(html,'utf8');
   if (original) {
     // Release may update copy/SEO; never silently substitute a different
     // site template or change existing scripts/photos/navigation by mistake.
     const signature = text => (text.match(/<[/]?[a-z][a-z0-9-]*(?=[\s/>])/gi)||[]).join('|').toLowerCase();
     const resources = text => [...text.matchAll(/<(?:img|script|link)\b[^>]*\b(?:src|href)\s*=\s*["']([^"']+)["']/gi)].map(m=>m[1]).join('|');
     const managed=Boolean(item.hero_file) || (Array.isArray(item.body_blocks) && item.body_blocks.length>0);
     if (process.env.AEROVENTA_PRIVATE_DRAFT_CANDIDATE!=='1' && managed && item.body_blocks.some(b=>b.block_id?.fact_checked!==true))
       throw Error('Managed CMS block has not been fact-checked: '+p);
     if (essentialUrls(original.toString('utf8')).join('|') !== essentialUrls(html).join('|'))
       throw Error('Scripts/styles changed unexpectedly: '+p);
     if (!managed && signature(original.toString('utf8')) !== signature(html))
       throw Error('Accepted live DOM structure differs from Astro candidate: '+p);
     const oldImages=[...original.toString('utf8').matchAll(/<img\b[^>]*\bsrc\s*=\s*["']([^"']+)["']/gi)].map(m=>m[1]);
     const newImages=[...html.matchAll(/<img\b[^>]*\bsrc\s*=\s*["']([^"']+)["']/gi)].map(m=>m[1]);
     for (const ref of newImages) {
       if (!oldImages.includes(ref) && !/^\/cms-media\/[a-f0-9]{64}\.(?:png|jpe?g|webp|avif)$/.test(ref))
         throw Error('Changed image not in immutable CMS media namespace: '+p);
     }
     if (!managed && resources(original.toString('utf8')) !== resources(html))
       throw Error('Resource drift outside managed CMS blocks: '+p);
   }
   if(original?.equals(proposed)&&process.env.AEROVENTA_PRIVATE_DRAFT_CANDIDATE!=='1')throw Error('No difference from currently accepted public page: '+p);
   // A new article cannot be silently orphaned. The same approved change
   // batch must include /blog/ with a visible HTML link to the new URL.
   if(!existed && !requiredPaths.includes('/blog/'))
     throw Error('New article requires approved /blog/ update in the same release: '+p);
   const target=path.resolve(root,rel);
   if(!target.startsWith(root+path.sep))throw Error('Unsafe path');
   await mkdir(path.dirname(target),{recursive:true});await writeFile(target,proposed);
   const rollback=path.resolve(root,'__rollback__',rel);
   await mkdir(path.dirname(rollback),{recursive:true});
   await writeFile(rollback,original||Buffer.alloc(0));
   const before=original||Buffer.alloc(0);
   files.push({path:rel,cms_id:item.id,cms_approved_at:item.owner_approved_at,is_new:!existed,sitemap_include:item.sitemap_include===true,
     sha256_before:digest(before),sha256_after:digest(proposed),
     bytes_before:before.length,bytes_after:proposed.length});
 }
 // New articles still require a selected visible /blog/ link. Existing
 // approved indexable pages may become sitemap-eligible without being new.
 const newlyCreated=files.filter(f=>f.is_new===true);
 if(newlyCreated.length){
   const blog=await readFile(path.resolve(root,'blog/index.html'),'utf8');
   for(const row of newlyCreated){
     const route='/'+row.path.slice(0,-'index.html'.length);
     if(!blog.includes('href="'+route+'"') && !blog.includes("href='"+route+"'"))
       throw Error('Updated /blog/ must link to new article: '+route);
   }
 }
 const sitemapRequest=await fetch(new URL('/sitemap.xml',SITE),{
   redirect:'error',headers:{Accept:'application/xml'},
   signal:AbortSignal.timeout(25000)});
 if(sitemapRequest.status!==200)throw Error('Current sitemap is not HTTP 200');
 const sitemapBefore=Buffer.from(await sitemapRequest.arrayBuffer());
 if(sitemapBefore.length<30||sitemapBefore.length>2000000)throw Error('Unsafe sitemap length');
 const originalXml=sitemapBefore.toString('utf8');
 const updatedXml=mergeSitemap(originalXml,files.map(row=>({route:'/'+row.path.slice(0,-'index.html'.length),is_new:row.is_new,sitemap_include:row.sitemap_include})));
 if(updatedXml!==originalXml){
   const after=Buffer.from(updatedXml,'utf8');
   await writeFile(path.resolve(root,'sitemap.xml'),after);
   await mkdir(path.resolve(root,'__rollback__'),{recursive:true});
   await writeFile(path.resolve(root,'__rollback__/sitemap.xml'),sitemapBefore);
   files.push({path:'sitemap.xml',is_sitemap:true,
     sha256_before:digest(sitemapBefore),sha256_after:digest(after),
     bytes_before:sitemapBefore.length,bytes_after:after.length});
 }
 const mediaSource=JSON.parse(await readFile(path.resolve(root,'media-registry.json'),'utf8'));
 if(mediaSource.format!=='AEROVENTA_CMS_MEDIA_REGISTRY_V1'||mediaSource.source_sha!==process.env.GITHUB_SHA)
   throw Error('Untrusted media manifest');
 const media=[];
 const emittedHtml=(await Promise.all(files.map(f=>readFile(path.resolve(root,f.path),'utf8')))).join('\n');
 for(const file of Object.values(mediaSource.files||{})){
   if(!emittedHtml.includes(file.path))continue;
   const rel=file.path.replace(/^\//,'');
   if(!/^cms-media\/[a-f0-9]{64}\.(?:png|jpe?g|webp|avif)$/.test(rel))throw Error('Unsafe media pathname');
   const bytes=await readFile(path.resolve(dist,rel));
   if(digest(bytes)!==file.sha256||bytes.length!==file.bytes||!rel.includes(file.sha256))
     throw Error('Media file drift at '+rel);
   const target=path.resolve(root,rel);
   await mkdir(path.dirname(target),{recursive:true});await writeFile(target,bytes);
   if(!media.some(m=>m.path===rel))media.push({path:rel,sha256_after:file.sha256,bytes_after:file.bytes});
   // Astro's responsive optimizer adds image-set URLs. Deliver exactly the
   // derivatives of the new SHA-addressed source, never orphan srcset URLs.
   const delivery=JSON.parse(await readFile(path.resolve('reports/WEB_IMAGE_DELIVERY_AUDIT.json'),'utf8'));
   const image=delivery.items.find(entry=>entry.asset===file.path);
   for(const variant of image?.variants||[]){
     if(!emittedHtml.includes(variant.url))continue;
     const derived=variant.url.replace(/^\//,'');
     if(!/^media\/responsive\/[a-f0-9]{16}-[0-9]{3,4}\.webp$/.test(derived))throw Error('Unsafe responsive media path');
     const payload=await readFile(path.resolve(dist,derived));
     if(payload.length<100||payload.length>18*1024*1024)throw Error('Oversized responsive media');
     const target2=path.resolve(root,derived);
     await mkdir(path.dirname(target2),{recursive:true});await writeFile(target2,payload);
     if(!media.some(m=>m.path===derived))media.push({path:derived,sha256_after:digest(payload),bytes_after:payload.length});
   }
 }
 const referenced=[...new Set([...emittedHtml.matchAll(/\/cms-media\/[a-f0-9]{64}\.(?:png|jpe?g|webp|avif)/g)].map(m=>m[0].slice(1)))];
 if(referenced.some(p=>!media.some(m=>m.path===p)))throw Error('Missing CMS media dependency');
 const manifest={format:'aeroventa-astro-selective-approved-release-v1',mode:'REVIEW_ONLY_NO_DEPLOY',source_sha:process.env.GITHUB_SHA||null,approved_paths:requiredPaths,files,media};
 await writeFile(path.resolve(root,'manifest.json'),JSON.stringify(manifest,null,2)+'\n');
 console.log('ASTRO_SELECTIVE_CANDIDATE_PASS files='+files.length+' paths='+requiredPaths.join(','));
}

// Owner-approved metadata-only release of the retained public site. This mode
// takes exact current LIVE bytes and an immutable source policy; it does NOT
// publish CMS drafts, overwrite approved copy or run a production full build.
// Existing CMS release mode and protected FTPS workflow stay independent.
function indexOnlyHtml(original,p) {
 const tags=(original.match(/<meta\b[^>]*>/gi)||[]).filter(t=>htmlAttr(t,'name').toLowerCase()==='robots');
 if(tags.length!==1||htmlAttr(tags[0],'content')!=='noindex,follow')
   throw Error('Expected exactly one current noindex,follow meta: '+p);
 const oldTag=tags[0];
 const newTag=oldTag.replace(/(\bcontent\s*=\s*["'])noindex,follow(["'])/i,'$1index,follow$2');
 if(newTag===oldTag)throw Error('Cannot safely alter exact robots tag: '+p);
 const result=original.replace(oldTag,newTag);
 if(result.replace(newTag,oldTag)!==original)throw Error('Metadata-only inverse proof failed: '+p);
 validateHtml(result,p,{content_type:'page'});
 return result;
}
async function ownerIndexMetadataRelease() {
 const sourceSha=process.env.GITHUB_SHA||'';
 if(!/^[a-f0-9]{40}$/.test(sourceSha))throw Error('Exact reviewed source SHA required');
 const policyBytes=await readFile(path.resolve('apps/web/src/data/public-index-policy.json'));
 const policy=JSON.parse(policyBytes.toString('utf8'));
 if(policy.format!=='AEROVENTA_OWNER_PUBLIC_INDEX_POLICY_V1'||policy.origin!==SITE)
   throw Error('Invalid Owner public index policy');
 const selected=policy.newly_indexable_paths;
 const beforePaths=policy.already_indexable_paths;
 const excluded=policy.deferred_noindex_paths;
 const known=[...beforePaths,...selected,...excluded];
 const phases={'2026-12-27-ready-11':[32,11,6],'2026-12-27-all-public-48':[43,5,1]};
 const counts=phases[policy.version];
 if(!counts||beforePaths.length!==counts[0]||selected.length!==counts[1]||excluded.length!==counts[2]||known.length!==49||!allDifferent(known)||known.some(p=>!pathOk(p))||
    !excluded.includes('/privacy/')||selected.includes('/privacy/'))
   throw Error('Unexpected approved public index policy scope');
 if(requiredPaths.length!==selected.length||requiredPaths.some((p,i)=>p!==selected[i]))
   throw Error('Exact Owner-selected policy paths required');
 const expected=new Map(policy.expected_before_html.map(r=>[r.route,r.sha256]));
 if(expected.size!==selected.length||selected.some(p=>!/^[a-f0-9]{64}$/.test(expected.get(p)||'')))
   throw Error('Missing immutable current HTML digest');
 const files=[];
 await mkdir(root,{recursive:true});
 const payloads=await Promise.all(selected.map(async p=>{
   const response=await get(new URL(p,SITE),{headers:{Accept:'text/html','Cache-Control':'no-cache','Accept-Encoding':'identity'}});
   if(response.status!==200||response.headers.get('x-robots-tag')||(response.headers.get('content-type')||'').indexOf('text/html')<0)
     throw Error('Current output not eligible for metadata-only release: '+p);
   const before=Buffer.from(await response.arrayBuffer());
   if(digest(before)!==expected.get(p))throw Error('Current exact accepted HTML drift: '+p);
   const proposed=Buffer.from(indexOnlyHtml(before.toString('utf8'),p),'utf8');
   const rel=p==='/'?'index.html':p.slice(1)+'index.html';
   return {p,rel,before,proposed};
 }));
 const sr=await get(new URL('/sitemap.xml',SITE),{headers:{Accept:'application/xml','Cache-Control':'no-cache','Accept-Encoding':'identity'}});
 const sb=Buffer.from(await sr.arrayBuffer());
 if(digest(sb)!==policy.expected_before_sitemap_sha256)throw Error('Current accepted sitemap drift');
 const xml=sb.toString('utf8');
 const oldEntries=[...xml.matchAll(/<loc>\s*([^<]+?)\s*<\/loc>/g)].map(m=>m[1].trim());
 const expectedOld=new Set(beforePaths.map(p=>new URL(p,SITE).toString()));
 if(oldEntries.length!==beforePaths.length||!allDifferent(oldEntries)||oldEntries.some(u=>!expectedOld.has(u)))throw Error('Current sitemap not exact approved baseline');
 const next=mergeSitemap(xml,selected.map(route=>({route,is_new:false})));
 const nextEntries=[...next.matchAll(/<loc>\s*([^<]+?)\s*<\/loc>/g)].map(m=>m[1].trim());
 const expectedNew=new Set([...beforePaths,...selected].map(p=>new URL(p,SITE).toString()));
 if(nextEntries.length!==beforePaths.length+selected.length||!allDifferent(nextEntries)||nextEntries.some(u=>!expectedNew.has(u)))throw Error('Sitemap union not exactly approved');
 payloads.push({p:'/sitemap.xml',rel:'sitemap.xml',before:sb,proposed:Buffer.from(next,'utf8')});
 for(const row of payloads){
   const target=path.resolve(root,row.rel), rollback=path.resolve(root,'__rollback__',row.rel);
   if(!target.startsWith(root+path.sep)||!rollback.startsWith(path.resolve(root,'__rollback__')+path.sep))throw Error('Unsafe package path');
   await mkdir(path.dirname(target),{recursive:true}); await writeFile(target,row.proposed);
   await mkdir(path.dirname(rollback),{recursive:true}); await writeFile(rollback,row.before);
   files.push({path:row.rel,route:row.p,sha256_before:digest(row.before),sha256_after:digest(row.proposed),bytes_before:row.before.length,bytes_after:row.proposed.length});
 }
 const manifest={format:'aeroventa-owner-index-metadata-release-v1',mode:'REVIEW_ONLY_NO_DEPLOY',source_sha:sourceSha,policy_version:policy.version,policy_sha256:digest(policyBytes),approved_paths:selected,prior_sitemap_count:beforePaths.length,result_sitemap_count:beforePaths.length+selected.length,files};
 await writeFile(path.resolve(root,'manifest.json'),JSON.stringify(manifest,null,2)+'\n');
 console.log('OWNER_INDEX_METADATA_CANDIDATE_PASS pages='+selected.length+' sitemap='+nextEntries.length+' files='+files.length);
}
if(process.argv.includes('--self-test')){
 if(!pathOk('/blog/detail/ntff-polisan/')||pathOk('/../etc/')||allDifferent(['a','a']))throw Error('Path gate failed');
 const str='<html><head><title>Test</title><meta name="robots" content="index,follow"><link rel="canonical" href="https://aeroventa.ru/blog/detail/example/"></head><body><main><article class="article-page">abc</article></main></body></html>';
 validateHtml(str,'/blog/detail/example/',{content_type:'article'});
 try{validateHtml(str.replace('index,follow','noindex'),'/blog/detail/example/',{content_type:'article'});throw Error('Fail-closed gate missing');}catch(e){if(e.message==='Fail-closed gate missing')throw e}
 const base='<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://aeroventa.ru/</loc></url></urlset>';
 const result=mergeSitemap(base,[{route:'/',is_new:false},{route:'/existing/',is_new:false},{route:'/blog/detail/new/',is_new:true}]);
 if(!result.includes('<loc>https://aeroventa.ru/existing/</loc>')||!result.includes('<loc>https://aeroventa.ru/blog/detail/new/</loc>')||mergeSitemap(result,[{route:'/existing/',is_new:false}])!==result)throw Error('Newly eligible existing route or idempotent sitemap gate failed');
 for(const [candidate,label] of [[str.replace('index,follow','index,nofollow'),'nofollow'],[str.replace('https://aeroventa.ru/blog/detail/example/','https://aeroventa.ru/'),'noncanonical']]){
  let blocked=false;try{validateHtml(candidate,'/blog/detail/example/',{content_type:'article'})}catch{blocked=true}
  if(!blocked)throw Error('Fail-closed gate absent for '+label);
 }
 let duplicateBlocked=false;try{mergeSitemap(base,[{route:'/',is_new:true}])}catch{duplicateBlocked=true}
 if(!duplicateBlocked)throw Error('Unexpected new route present in sitemap');
 const noindex=str.replace('index,follow','noindex,follow');
 if(indexOnlyHtml(noindex,'/blog/detail/example/')!==str)throw Error('Metadata-only exact change test failed');
 const liveAssets='<link rel="stylesheet" href="/_astro/experience.jhohWzQj.css"><link rel="stylesheet" href="/_astro/BaseLayout.V-7MZmei.css"><link rel="stylesheet" href="/project-transfer-client.css"><script src="/_astro/PremiumExperience.astro_astro_type_script_index_0_lang.2065aa3ffbf3.js"></script><meta name="aeroventa:source" content="0dae1dd7bc463cba8266cb1b636f68c2b7f86fa1">';
 const driftedAssets='<link rel="stylesheet" href="/_astro/experience.B6Gah21g.css"><link rel="stylesheet" href="/project-transfer-client.css"><link rel="stylesheet" href="/_astro/BaseLayout.V-7MZmei.css"><script src="/_astro/PremiumExperience.astro_astro_type_script_index_0_lang.9QzHtBV8.js"></script><meta name="aeroventa:source" content="4f46053bc85d097ab895ea6484b91642e2e6bca6">';
 if(alignAcceptedAssets(liveAssets,driftedAssets)!==liveAssets)throw Error('Accepted live asset alignment failed');
 let unknownAssetBlocked=false;try{alignAcceptedAssets(liveAssets,driftedAssets.replace('experience.B6Gah21g.css','unknown.B6Gah21g.css'));}catch{unknownAssetBlocked=true;}
 if(!unknownAssetBlocked)throw Error('Unknown candidate asset was accepted');
 for(const invalid of [str,noindex.replace('noindex,follow','noindex,nofollow'),noindex.replace('/blog/detail/example/','/other/')]){
  let failed=false;try{indexOnlyHtml(invalid,'/blog/detail/example/')}catch{failed=true}
  if(!failed)throw Error('Unsafe metadata-only source accepted');
 }
 const sitemapFixture='<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://aeroventa.ru/</loc></url></urlset>';
 for(const row of [{route:'/privacy/',is_new:false},{route:'/blog/detail/new-draft/',is_new:true,sitemap_include:false}]){
  if(mergeSitemap(sitemapFixture,[row])!==sitemapFixture)throw Error('Noindex route leaked into sitemap');
 }
 const privatePage=str.replace('/blog/detail/example/','/privacy/').replace('index,follow','noindex,follow');
 validateHtml(privatePage,'/privacy/',{content_type:'page',robots_index:false});
 let rejected=false;try{validateHtml(privatePage.replace('noindex,follow','index,follow'),'/privacy/',{content_type:'page',robots_index:false});}catch{rejected=true;}
 if(!rejected)throw Error('Privacy indexing regression accepted');
 console.log('ASTRO_SELECTIVE_SELF_TEST_PASS');
} else if(process.argv.includes('--owner-index-metadata-release')) {
 ownerIndexMetadataRelease().catch(e=>{console.error('OWNER_INDEX_METADATA_BLOCKED: '+e.message);process.exitCode=1;});
} else {
 generate().catch(e=>{console.error('ASTRO_SELECTIVE_BLOCKED: '+e.message);process.exitCode=1;});
}
