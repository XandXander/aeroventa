/**
 * Versioned Owner-approved PUBLIC INDEX POLICY. This is an output gate,
 * not a CMS write or source of editorial content. Never converts draft to
 * published, never makes fixture/review builds indexable, never overrides
 * a contradictory record. A new Owner decision updates the policy version.
 */
type IndexPolicy = {
  format:string; version:string; origin:string;
  already_indexable_paths:string[]; newly_indexable_paths:string[];
  deferred_noindex_paths:string[];
};
type RecordLike = {
  path:string; status?:string; owner_approved_at?:unknown;
  robots_index?:boolean; robots_follow?:boolean; sitemap_include?:boolean;
  canonical_override?:string|null;
};
export function assertPublicIndexPolicy(policy:IndexPolicy, records:RecordLike[], selection?:string[], privateDraftCandidate=false) {
  if(policy.format!=='AEROVENTA_OWNER_PUBLIC_INDEX_POLICY_V1'||policy.origin!=='https://aeroventa.ru')
    throw new Error('Unrecognized Owner public index policy');
  const shouldIndex=new Set([...policy.already_indexable_paths,...policy.newly_indexable_paths]);
  const shouldRemainNoindex=new Set(policy.deferred_noindex_paths);
  const known=new Set([...shouldIndex,...shouldRemainNoindex]);
  if(known.size!==policy.already_indexable_paths.length+policy.newly_indexable_paths.length+policy.deferred_noindex_paths.length||
     [...known].some(p=>!/^\/(?:[a-z0-9-]+\/)*$/.test(p)))
    throw new Error('Invalid or overlapping Owner public index policy routes');
  const selected=selection===undefined?known:new Set(selection);
  const byPath=new Map(records.map(record=>[record.path,record]));
  if(byPath.size!==records.length)throw new Error('Duplicate records in Owner public index gate');
  for(const path of selected){
    if(!known.has(path))continue; // truly new content keeps existing approval gates
    const item=byPath.get(path);
    if(!item || (privateDraftCandidate ? item.status!=='draft'||item.owner_approved_at!==null : item.status!=='published'||!item.owner_approved_at))
      throw new Error('Owner public index policy: published, approved record missing '+path);
    const expected=shouldIndex.has(path);
    let canonical='';
    try{canonical=new URL(item.canonical_override||path,policy.origin).toString()}catch{}
    if(item.robots_index!==expected||item.robots_follow!==true||item.sitemap_include!==expected||
       canonical!==new URL(path,policy.origin).toString())
      throw new Error('Owner public index policy conflicts with CMS flags/canonical; do not publish '+path);
  }
}
