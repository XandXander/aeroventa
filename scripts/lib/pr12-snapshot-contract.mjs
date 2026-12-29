import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
export const fieldNames=JSON.parse(readFileSync(new URL('../../migration/review-snapshot-fields-v1.json',import.meta.url),'utf8'));
export function stable(value){if(Array.isArray(value))return value.map(stable);if(value&&typeof value==='object')return Object.fromEntries(Object.keys(value).sort().map(k=>[k,stable(value[k])]));return value;}
export const canonical=value=>JSON.stringify(stable(value));
export function contentRevision(item){
 const copy=structuredClone(item);delete copy.status;delete copy.owner_approved_at;
 if(Array.isArray(copy.body_blocks)){copy.body_blocks.sort((a,b)=>(a.sort||0)-(b.sort||0)||String(a.block_id?.id||'').localeCompare(String(b.block_id?.id||'')));for(const map of copy.body_blocks)if(map.block_id)delete map.block_id.fact_checked;}
 return createHash('sha256').update(canonical(copy)).digest('hex');
}
