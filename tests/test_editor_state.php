<?php
declare(strict_types=1);
// Explicit source fixture. Does NOT claim actual Directus or production testing.
final class EditorResponse extends RuntimeException {
    public function __construct(public int $status,public array $payload){parent::__construct((string)($payload['error']??$payload['message']??''));}
}
define('AEROVENTA_EDITOR_ENTRY',true);
const MAX_FIELD_LENGTH=['title'=>240,'h1'=>240,'seo_title'=>240,'seo_description'=>480];
function respond(int $status,array $payload): never {throw new EditorResponse($status,$payload);}
function safeId(string $id): string {if(!preg_match('/^[a-f0-9-]{36}$/iD',$id))respond(400,[]);return $id;}
function csrf():void{}
function body():array{return $GLOBALS['input'];}
function ownerAdmin():bool{return true;}
function errorResponse(int $status):never{respond($status,['error'=>'upstream']);}
function requestCms(string $method,string $route,?array $data=null):array{
    $GLOBALS['calls'][]=[$method,$route,$data];
    if(str_starts_with($route,'/files/')&&$method==='GET')return ['status'=>200,'data'=>['data'=>['id'=>substr($route,7,36),'type'=>'image/jpeg']]];
    if(str_starts_with($route,'/files?')&&$method==='GET'){
        parse_str((string)parse_url($route,PHP_URL_QUERY),$query);$offset=((int)($query['page']??1)-1)*100;
        return ['status'=>200,'data'=>['data'=>array_slice($GLOBALS['files'],$offset,100)]];
    }
    if(str_starts_with($route,'/items/content/')&&$method==='GET')return ['status'=>200,'data'=>['data'=>$GLOBALS['record']]];
    if(str_starts_with($route,'/items/content/')&&$method==='PATCH'){
        foreach(($data['body_blocks']['update']??[]) as $next)foreach($GLOBALS['record']['body_blocks'] as &$map)if($map['id']===$next['id'])$map['block_id']=array_replace($map['block_id'],$next['block_id']);unset($map);
        foreach($data as $key=>$value)if($key!=='body_blocks')$GLOBALS['record'][$key]=$value;
        return ['status'=>200,'data'=>['data'=>$GLOBALS['record']]];
    }
    throw new RuntimeException('Unexpected fixture call '.$method.' '.$route);
}
function check(bool $ok,string $message):void {if(!$ok)throw new RuntimeException($message);}
function response(callable $fn,int $status):EditorResponse{
    try{$fn();throw new RuntimeException('Missing response');}catch(EditorResponse $e){check($e->status===$status,'Wrong response '.$e->status.' '.$e->getMessage());return $e;}
}
$testRoot=sys_get_temp_dir().'/av-editor-test-'.bin2hex(random_bytes(8));mkdir($testRoot.'/public_html',0700,true);
copy(__DIR__.'/../admin/aeroventa-admin/public_html/editor-state.php',$testRoot.'/public_html/editor-state.php');require $testRoot.'/public_html/editor-state.php';
$id='00000000-0000-4000-8000-000000000001';$calls=[];$files=array_map(static fn($i)=>['id'=>(string)$i],range(1,251));
$base=['version'=>1,'page'=>'/about/','fields'=>[['key'=>'field1','kind'=>'text','node'=>'/html[1]/body[1]/main[1]/h1[1]','attribute'=>null,'baseline'=>'Заголовок','value'=>'Заголовок','source_sha256'=>str_repeat('a',64)]]];
try{
    $all=editorAllItems('/files','id','id');check(count($all)===251,'Truncated pagination');
    $edited=$base;$edited['fields'][0]['value']='Новая строка';check(editorValidDomData($base,$edited),'Valid Unicode edit refused');
    $bad=$edited;$bad['fields'][0]['baseline']='Подмена';check(!editorValidDomData($base,$bad),'Baseline substitution accepted');
    $bad=$edited;$bad['fields'][0]['node']='/other[1]';check(!editorValidDomData($base,$bad),'Selector substitution accepted');
    $bad=$edited;$bad['fields'][0]['value']='';check(!editorValidDomData($base,$bad),'Blank H1 accepted');
    $link=$base;$link['fields'][0]['kind']='link';$link['fields'][0]['attribute']='href';$link['fields'][0]['value']='/about/';
    foreach(['javascript:alert(1)','//evil.example/','/../private/','/a\\b','/a" onclick="bad'] as $url){$bad=$link;$bad['fields'][0]['value']=$url;check(!editorValidDomData($link,$bad),'Unsafe URL accepted');}
    $record=['id'=>$id,'path'=>'/about/','h1'=>'Заголовок','status'=>'draft','owner_approved_at'=>null,'body_blocks'=>[
        ['id'=>1,'sort'=>0,'block_id'=>['id'=>'00000000-0000-4000-8000-000000000101','block_type'=>'dom_fields','data'=>$base,'fact_checked'=>true]],
        ['id'=>2,'sort'=>1,'block_id'=>['id'=>'00000000-0000-4000-8000-000000000102','block_type'=>'dom_fields','data'=>$base,'fact_checked'=>true]]]];
    $input=['id'=>$id,'blocks'=>[['map_id'=>1,'before'=>$base,'data'=>$edited],['map_id'=>2,'before'=>$base,'data'=>$edited]]];$calls=[];
    response(fn()=>editorSavePage('POST'),200);$writes=array_values(array_filter($calls,static fn($c)=>$c[0]==='PATCH'));
    check(count($writes)===1&&count($writes[0][2]['body_blocks']['update'])===2,'Split mutation');
    check(count(glob($testRoot.'/private/.editor-history/'.$id.'/*.json'))===1,'Missing pre-write snapshot');
    $calls=[];response(fn()=>editorSavePage('POST'),409);check(!array_filter($calls,static fn($c)=>$c[0]==='PATCH'),'Stale request wrote data');
    $input['blocks'][0]['map_id']=999;$calls=[];response(fn()=>editorSavePage('POST'),409);check(!array_filter($calls,static fn($c)=>$c[0]==='PATCH'),'Foreign relation wrote data');
    echo "EDITOR_STATE_SOURCE_FIXTURE_PASS pagination=251 atomic_payload=2 snapshot stale_request foreign_relation unicode immutable_selectors unsafe_urls\n";
}finally{
    $files=new RecursiveIteratorIterator(new RecursiveDirectoryIterator($testRoot,FilesystemIterator::SKIP_DOTS),RecursiveIteratorIterator::CHILD_FIRST);
    foreach($files as $entry){if($entry->isDir())rmdir($entry->getPathname());else unlink($entry->getPathname());}rmdir($testRoot);
}
