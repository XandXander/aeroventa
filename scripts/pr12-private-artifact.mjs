#!/usr/bin/env node
/** Encrypt the existing immutable review ZIP; no new service/API credential. */
import {createCipheriv,createDecipheriv,hkdfSync,randomBytes,createHash} from 'node:crypto';
import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
const FORMAT='AEROVENTA_PRIVATE_REVIEW_ENVELOPE_V1';
const CONTEXT=Buffer.from('AEROVENTA/private-reviewed-artifact/v1');
const MAX=55_000_000;
function key(secret,salt){if(typeof secret!=='string'||secret.length<20||secret.length>2048)throw Error('Existing reader credential unavailable');return Buffer.from(hkdfSync('sha256',Buffer.from(secret),salt,CONTEXT,32));}
export function seal(bytes,secret,source){
 if(!Buffer.isBuffer(bytes)||bytes.length<100||bytes.length>MAX||!/^[a-f0-9]{40}$/.test(source))throw Error('Invalid private review payload');
 const salt=randomBytes(16),iv=randomBytes(12),k=key(secret,salt),cipher=createCipheriv('aes-256-gcm',k,iv);cipher.setAAD(Buffer.from(FORMAT+'\n'+source));
 const ciphertext=Buffer.concat([cipher.update(bytes),cipher.final()]);k.fill(0);
 return Buffer.from(JSON.stringify({format:FORMAT,source_sha:source,salt:salt.toString('base64'),iv:iv.toString('base64'),tag:cipher.getAuthTag().toString('base64'),ciphertext:ciphertext.toString('base64')}));
}
export function unseal(raw,secret,source){
 if(raw.length>MAX*1.4+2000)throw Error('Private review envelope too large');const data=JSON.parse(raw.toString('utf8'));
 if(data.format!==FORMAT||data.source_sha!==source)throw Error('Private review provenance mismatch');
 const salt=Buffer.from(data.salt||'','base64'),iv=Buffer.from(data.iv||'','base64'),tag=Buffer.from(data.tag||'','base64'),ciphertext=Buffer.from(data.ciphertext||'','base64');
 if(salt.length!==16||iv.length!==12||tag.length!==16||ciphertext.length<100||ciphertext.length>MAX)throw Error('Invalid private review envelope');
 const k=key(secret,salt),decipher=createDecipheriv('aes-256-gcm',k,iv);decipher.setAAD(Buffer.from(FORMAT+'\n'+source));decipher.setAuthTag(tag);
 try{return Buffer.concat([decipher.update(ciphertext),decipher.final()]);}finally{k.fill(0);}
}
async function main(){const [op,input,output]=process.argv.slice(2),secret=process.env.DIRECTUS_STATIC_TOKEN,source=process.env.GITHUB_SHA;
 if(op==='--self-test'){
  const bytes=Buffer.from('private fixture: '.repeat(100)),fixture='fixture-only-existing-reader-token',sha='a'.repeat(40);const sealed=seal(bytes,fixture,sha);
  if(!unseal(sealed,fixture,sha).equals(bytes)||sealed.includes(bytes))throw Error('Private envelope roundtrip failed');
  for(const [secret,source] of [['wrong-fixture-token-long-enough',sha],[fixture,'b'.repeat(40)]]){let denied=false;try{unseal(sealed,secret,source)}catch{denied=true}if(!denied)throw Error('Wrong recipient/provenance accepted');}
  const damaged=JSON.parse(sealed);damaged.tag=Buffer.alloc(16).toString('base64');let denied=false;try{unseal(Buffer.from(JSON.stringify(damaged)),fixture,sha)}catch{denied=true}if(!denied)throw Error('Tampered envelope accepted');
  console.log('PRIVATE_REVIEW_ENVELOPE_SELF_TEST_PASS');return;
 }
 if(!['encrypt','decrypt'].includes(op)||!input||!output)throw Error('Usage encrypt|decrypt input output');
 const raw=await fs.readFile(input);const result=op==='encrypt'?seal(raw,secret,source):unseal(raw,secret,source);await fs.writeFile(output,result,{mode:0o600});
 console.log('PRIVATE_REVIEW_'+op.toUpperCase()+'_PASS bytes='+result.length+' sha256='+createHash('sha256').update(result).digest('hex'));
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href)main().catch(()=>{console.error('PRIVATE_REVIEW_ENVELOPE_BLOCKED');process.exitCode=1});
