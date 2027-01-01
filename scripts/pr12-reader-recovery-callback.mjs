#!/usr/bin/env node
/** Delivers only the EXISTING masked reader credential to the owner-approved operation. */
const nonce=process.env.AEROVENTA_REPAIR_NONCE,secret=process.env.DIRECTUS_STATIC_TOKEN;
async function main(){
 if(!/^[a-f0-9]{32}$/.test(nonce||'')||!secret||secret.length<20)throw Error('Existing reader recovery inputs unavailable');
 const oidcUrl=new URL(process.env.ACTIONS_ID_TOKEN_REQUEST_URL);oidcUrl.searchParams.set('audience','https://admin.aeroventa.ru/build-reader-recovery');
 const response=await fetch(oidcUrl,{redirect:'error',headers:{Authorization:'Bearer '+process.env.ACTIONS_ID_TOKEN_REQUEST_TOKEN},signal:AbortSignal.timeout(20000)});
 if(!response.ok)throw Error('GitHub operation identity unavailable');const identity=await response.json();if(typeof identity.value!=='string')throw Error('GitHub operation identity absent');
 const result=await fetch('https://admin.aeroventa.ru/index.php?action=reader_repair_callback',{method:'POST',redirect:'error',headers:{Authorization:'Bearer '+identity.value,'X-Aeroventa-Workflow-Identity':'Bearer '+identity.value,'Content-Type':'application/json'},body:JSON.stringify({nonce,existing_reader_token:secret}),signal:AbortSignal.timeout(180000)});
 const payload=await result.json().catch(()=>({}));if(!result.ok||payload.ok!==true){const codes={'Требуется подписанная операция':'SIGNED_HEADER_MISSING','Неверная подпись операции':'SIGNATURE_FORMAT','Неподдерживаемая подпись':'SIGNATURE_ALGORITHM','Подпись или область операции не подтверждена':'SIGNATURE_OR_CLAIMS','Нет согласования владельца':'OWNER_GRANT_MISSING','Согласование владельца отозвано':'OWNER_SESSION_REVOKED','Владелец операции изменился':'OWNER_CHANGED','Требуется действующая сессия владельца':'OWNER_REFRESH_REQUIRED'};const f=payload.failure||{};const safe=v=>typeof v==='string'&&/^[A-Za-z0-9_ .\/-]{1,120}$/.test(v)?v:'unavailable';throw Error('Owner-approved reader recovery not confirmed: HTTP '+result.status+' reason='+(codes[payload.error]||'OTHER')+' stage='+safe(f.stage)+' api_status='+Number(f.http_status||0)+' api_code='+safe(f.api_code)+' api_field='+safe(f.api_field));}
 // Never print response strings, credentials, owner identifiers or JWTs.
 const v=payload.verified||{};if(v.new_secret_generated!==false||v.write_denied!==true||v.users_roles_requests_jobs_denied!==true||v.permission_rows!==9||v.collections_verified!==9||v.fields_match!==true||v.mime_filter!==true)throw Error('Reader recovery evidence incomplete');
 console.log('EXISTING_READER_RESTORED_READ_ONLY content='+Number(v.content_read)+' media='+Number(v.images_read)+' writes=DENIED protected_collections=DENIED new_keys=0');
}
main().catch(e=>{console.error(e.message);process.exitCode=1});
