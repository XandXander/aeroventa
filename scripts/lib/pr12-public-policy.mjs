import {readFileSync} from 'node:fs';
const policy=JSON.parse(readFileSync(new URL('../../apps/web/src/data/public-index-policy.json',import.meta.url),'utf8'));
const indexable=new Set([...policy.already_indexable_paths,...policy.newly_indexable_paths]);
const excluded=new Set(policy.deferred_noindex_paths);
/** Existing Owner-approved map determines PUBLIC output, never draft approval. */
export function effectivePublicPolicy(item){
 if(!indexable.has(item.path)&&!excluded.has(item.path))return item;
 const index=indexable.has(item.path);
 return {...item,robots_index:index,robots_follow:true,sitemap_include:index};
}
