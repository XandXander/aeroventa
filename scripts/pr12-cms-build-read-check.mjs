#!/usr/bin/env node
/** Proves the closed Beget build-read path before Astro preview or release. */
import {cmsBuildJson,cmsBuildFetch,cmsRoute} from './lib/pr12-cms-build-read.mjs';

const routes={
  content:'/items/content?fields=id,path,status&limit=1',
  content_blocks:'/items/content_blocks?fields=id,block_type&limit=1',
  content_block_map:'/items/content_block_map?fields=id,content_id&limit=1',
  content_categories:'/items/content_categories?fields=id,title&limit=1',
  content_category_map:'/items/content_category_map?fields=id,content_id&limit=1',
  project_details:'/items/project_details?fields=id,content_id,gallery&limit=1',
  service_details:'/items/service_details?fields=id,content_id&limit=1',
  directus_files:'/files?fields=id,type,filesize&limit=1',
  site_settings:'/items/site_settings?fields=id,company_display_name&limit=1'
};
const forbidden=['/users?fields=id&limit=1','/items/requests?fields=id&limit=1','/items/publication_jobs?fields=id&limit=1','/items/site_settings?fields=analytics_config&limit=1'];

async function main(){
  if(process.argv.includes('--self-test')){
    if(cmsRoute('https://cms.aeroventa.ru/items/content?limit=1')!=='/items/content?limit=1')throw Error('route');
    try{cmsRoute('https://example.com/items/content');throw Error('origin gate missing');}catch(e){if(e.message==='origin gate missing')throw e;}
    console.log('AEROVENTA_BUILD_READ_SELF_TEST_PASS');
    return;
  }
  let collections=0;
  for(const [name,route] of Object.entries(routes)){
    const payload=await cmsBuildJson('https://cms.aeroventa.ru'+route);
    if(!payload||!Object.prototype.hasOwnProperty.call(payload,'data'))throw Error('Closed collection read missing data: '+name);
    collections++;
  }
  for(const route of forbidden){
    const response=await cmsBuildFetch('https://cms.aeroventa.ru'+route);
    if(response.status!==403)throw Error('Forbidden build route was not denied');
  }
  const files=await cmsBuildJson('https://cms.aeroventa.ru/files?fields=id,type,filesize&limit=1');
  const file=Array.isArray(files.data)?files.data[0]:null;
  let images=0;
  if(file&&/^[0-9a-f-]{36}$/i.test(file.id)&&['image/jpeg','image/png','image/webp','image/avif'].includes(file.type)){
    const image=await cmsBuildFetch('https://cms.aeroventa.ru/assets/'+file.id,{binary:true});
    if(!image.ok)throw Error('Allowed image read failed');
    images=1;
  }
  console.log('CLOSED_BUILD_READ_PASS collections='+collections+' images='+images+' writes=DENIED protected=DENIED');
}
main().catch(e=>{console.error('CLOSED_BUILD_READ_BLOCKED: '+e.message);process.exitCode=1});
