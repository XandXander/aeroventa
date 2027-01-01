/** Closed CMS reads for the existing Astro build. GitHub never calls cms.aeroventa.ru. */
const ADMIN='https://admin.aeroventa.ru/index.php?action=build_read_callback';
const AUDIENCE='https://admin.aeroventa.ru/build-cms-read';
let cached=null;

export function cmsRoute(url){
  const parsed=url instanceof URL?url:new URL(String(url),'https://cms.aeroventa.ru');
  if(parsed.origin!=='https://cms.aeroventa.ru'||parsed.username||parsed.password||parsed.hash)
    throw Error('CMS build route is outside the closed reader');
  return parsed.pathname+parsed.search;
}

async function identity(){
  if(cached&&cached.until>Date.now()+30000)return cached.value;
  const request=process.env.ACTIONS_ID_TOKEN_REQUEST_URL,bearer=process.env.ACTIONS_ID_TOKEN_REQUEST_TOKEN;
  if(!request||!bearer)throw Error('GitHub operation identity unavailable');
  const oidc=new URL(request);oidc.searchParams.set('audience',AUDIENCE);
  const response=await fetch(oidc,{redirect:'error',headers:{Authorization:'Bearer '+bearer},signal:AbortSignal.timeout(20000)});
  if(!response.ok)throw Error('GitHub operation identity unavailable');
  const payload=await response.json();
  if(typeof payload.value!=='string'||payload.value.length<100)throw Error('GitHub operation identity absent');
  const exp=Number(JSON.parse(Buffer.from(payload.value.split('.')[1],'base64url').toString('utf8')).exp||0);
  cached={value:payload.value,until:exp*1000};
  return cached.value;
}

export async function cmsBuildFetch(url,{binary=false}={}){
  const nonce=process.env.AEROVENTA_BUILD_READ_NONCE,token=process.env.DIRECTUS_STATIC_TOKEN;
  if(!/^[a-f0-9]{32}$/.test(nonce||'')||!token||token.length<20)throw Error('Closed build read is not authorized');
  const jwt=await identity();
  const response=await fetch(ADMIN,{method:'POST',redirect:'error',signal:AbortSignal.timeout(30000),
    headers:{Authorization:'Bearer '+jwt,'X-Aeroventa-Workflow-Identity':'Bearer '+jwt,'Content-Type':'application/json',Accept:binary?'image/*':'application/json'},
    body:JSON.stringify({nonce,existing_reader_token:token,route:cmsRoute(url)})});
  return response;
}

export async function cmsBuildJson(url){
  const response=await cmsBuildFetch(url);
  if(!response.ok){
    let detail='';
    try{
      const payload=await response.clone().json();
      const message=payload?.errors?.[0]?.message||payload?.error||'';
      if(typeof message==='string'&&message)detail=' '+message.slice(0,180);
    }catch{}
    throw Error('Closed CMS read HTTP '+response.status+' '+cmsRoute(url).split('?')[0]+detail);
  }
  return response.json();
}

export async function cmsBuildBytes(url){
  const response=await cmsBuildFetch(url,{binary:true});
  if(!response.ok)throw Error('Closed CMS media HTTP '+response.status);
  return Buffer.from(await response.arrayBuffer());
}
