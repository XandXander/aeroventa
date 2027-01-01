<?php
declare(strict_types=1);
if (!defined('AEROVENTA_EDITOR_ENTRY')) {http_response_code(404);exit;}
/** Existing private admin storage only. Does not create a CMS, users or keys. */
function editorPrivateDirectory(string $name): string {
    $dir=dirname(__DIR__).'/private/'.$name;
    if(!is_dir($dir)&&!@mkdir($dir,0700,true)&&!is_dir($dir))throw new RuntimeException('Private editor storage unavailable');
    if(is_link($dir)||!is_writable($dir))throw new RuntimeException('Private editor storage is unsafe');
    return $dir;
}
/** Serialize ALL mutations made through this app, across PHP sessions/users.
 * This is not a database CAS for writes made outside this app. */
function editorMutationLock(string $id): void {
    $path=editorPrivateDirectory('.editor-locks').'/'.$id.'.lock';
    if(is_link($path))throw new RuntimeException('Unsafe lock');
    $lock=fopen($path,'c');
    if($lock===false)throw new RuntimeException('Editor lock unavailable');
    @chmod($path,0600);
    if(!flock($lock,LOCK_EX|LOCK_NB)){fclose($lock);respond(409,['error'=>'Материал сейчас сохраняется. Дождитесь результата и повторите.']);}
    register_shutdown_function(static function()use($lock):void{flock($lock,LOCK_UN);fclose($lock);});
}
function editorAllItems(string $route,string $fields,string $sort): array {
    $items=[];$ids=[];$page=1;
    do {
        $query=http_build_query(['fields'=>$fields,'limit'=>100,'page'=>$page,'sort'=>$sort], '', '&', PHP_QUERY_RFC3986);
        $r=requestCms('GET',$route.'?'.$query);
        if($r['status']!==200)errorResponse($r['status']);
        $rows=$r['data']['data']??null;
        if(!is_array($rows)||!array_is_list($rows))throw new RuntimeException('Invalid CMS page');
        foreach($rows as $row){
            $id=(string)($row['id']??'');
            if($id===''||isset($ids[$id]))respond(409,['error'=>'Список изменился при загрузке. Обновите его.']);
            $ids[$id]=true;$items[]=$row;
        }
        $page++;
        // Resource guard is explicit; never return a truncated list as complete.
        if($page>501)respond(413,['error'=>'Список слишком велик для одного запроса. Требуется выбор раздела.']);
    }while(count($rows)===100);
    return $items;
}
function editorCatalog(): array {
    $file=dirname(__DIR__).'/private/editor-catalog-v1.json';
    if(!is_file($file))respond(503,['error'=>'Карта блоков ещё не установлена. Обновление редактора не завершено.']);
    $catalog=json_decode((string)file_get_contents($file),true,512,JSON_THROW_ON_ERROR);
    if(($catalog['format']??null)!=='AEROVENTA_EDITOR_CATALOG_V1')throw new RuntimeException('Invalid editor catalog');
    return $catalog;
}
/** Capture graph BEFORE a mutation. Original media bytes are never overwritten. */
function editorSnapshot(string $id,string $reason): string {
    $r=requestCms('GET','/items/content/'.rawurlencode($id).'?fields=*,body_blocks.id,body_blocks.sort,body_blocks.block_id.id,body_blocks.block_id.block_type,body_blocks.block_id.data,body_blocks.block_id.fact_checked');
    if($r['status']!==200)errorResponse($r['status']);
    $row=$r['data']['data']??null;
    if(!is_array($row)||($row['id']??null)!==$id)throw new RuntimeException('Snapshot identity mismatch');
    $bytes=json_encode(['format'=>'AEROVENTA_EDITOR_SNAPSHOT_V1','captured_at'=>gmdate('c'),'reason'=>$reason,'record'=>$row],JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES|JSON_THROW_ON_ERROR);
    $dir=editorPrivateDirectory('.editor-history').'/'.$id;
    if(!is_dir($dir)&&!@mkdir($dir,0700)&&!is_dir($dir))throw new RuntimeException('History unavailable');
    $key=gmdate('Ymd\THis\Z').'-'.bin2hex(random_bytes(8));
    $file=$dir.'/'.$key.'.json';
    $h=fopen($file,'x');if($h===false)throw new RuntimeException('History write failed');
    try{@chmod($file,0600);if(fwrite($h,$bytes)!==strlen($bytes)||!fflush($h))throw new RuntimeException('Incomplete history write');}finally{fclose($h);}
    if(!hash_equals(hash('sha256',$bytes),(string)hash_file('sha256',$file)))throw new RuntimeException('Snapshot verification failed');
    return $key;
}
function editorNewDraft(string $method): never {
    if($method!=='POST')respond(405,['error'=>'Неверный метод']);csrf();
    $id=safeId((string)(body()['id']??''));
    $r=requestCms('GET','/items/content/'.$id.'?fields=id,status,owner_approved_at');
    if($r['status']!==200)errorResponse($r['status']);
    $row=$r['data']['data']??[];
    if(($row['status']??null)==='draft'&&empty($row['owner_approved_at']))respond(200,['ok'=>true,'message'=>'Черновик уже открыт.']);
    if(!ownerAdmin())respond(403,['error'=>'Новый черновик принятой версии открывает владелец.']);
    if((body()['confirmation']??'')!=='СОЗДАТЬ НОВЫЙ ЧЕРНОВИК')respond(422,['error'=>'Подтвердите создание черновика.']);
    $snapshot=editorSnapshot($id,'new_draft_from_approved');
    $update=requestCms('PATCH','/items/content/'.$id,['status'=>'draft','owner_approved_at'=>null]);
    if($update['status']!==200)errorResponse($update['status']);
    $check=requestCms('GET','/items/content/'.$id.'?fields=id,status,owner_approved_at');
    if($check['status']!==200||($check['data']['data']['status']??null)!=='draft'||!array_key_exists('owner_approved_at',$check['data']['data']??[])||($check['data']['data']['owner_approved_at']??null)!==null)
        respond(502,['error'=>'Сохранение принято, но результат не подтверждён. Обновите материал перед повтором.']);
    respond(200,['ok'=>true,'snapshot'=>$snapshot,'message'=>'Новый черновик открыт. Предыдущая редакция сохранена; публичный сайт не изменён.']);
}
function editorValidDomData(array $old,array $next): bool {
    $of=$old['fields']??null;$nf=$next['fields']??null;
    if(!is_array($of)||!is_array($nf)||!array_is_list($nf)||count($of)!==count($nf)||count($nf)<1||count($nf)>20)return false;
    $a=$old;$b=$next;unset($a['fields'],$b['fields']);if($a!==$b)return false;
    foreach($nf as $i=>$field){
        if(!is_array($field)||!isset($of[$i]))return false;
        $a=$field;$b=$of[$i];unset($a['value'],$b['value']);if($a!==$b)return false;
        $kind=$field['kind']??'';$v=$field['value']??null;
        if(!is_string($v)||!preg_match('//u',$v)||!in_array($kind,['text','alt','media','link'],true)||preg_match('/[\x00-\x08\x0B\x0C\x0E-\x1F]/',$v))return false;
        $limit=$kind==='text'?24000:($kind==='alt'?350:2048);
        if(preg_match_all('/./us',$v)>$limit||strlen($v)>$limit*4)return false;
        if(($kind==='link'||$kind==='media'||($kind==='text'&&preg_match('~/h1\[[0-9]+\]$~D',(string)($field['node']??''))))&&trim($v)==='')return false;
        if($kind==='link'&&(!str_starts_with($v,'/')||str_starts_with($v,'//')||str_contains($v,'..')||str_contains($v,'\\')||strpbrk($v,"\r\n\"'<>")!==false))return false;
        if($kind==='media'&&$v!==($of[$i]['value']??null)){
            if(preg_match('/^[a-f0-9-]{36}$/iD',$v)){
                $file=requestCms('GET','/files/'.rawurlencode($v).'?fields=id,type');
                if($file['status']!==200||!in_array($file['data']['data']['type']??null,['image/jpeg','image/png','image/webp','image/avif'],true))return false;
            }elseif(!preg_match('~^/[a-zA-Z0-9/_-]+\.(?:png|jpe?g|webp|avif)$~iD',$v)||str_contains($v,'..'))return false;
        }
    }
    return true;
}
function editorSavePage(string $method): never {
    if($method!=='POST')respond(405,['error'=>'Неверный метод']);csrf();$input=body();
    $id=safeId((string)($input['id']??''));
    $r=requestCms('GET','/items/content/'.$id.'?fields=id,h1,path,status,owner_approved_at,body_blocks.id,body_blocks.sort,body_blocks.block_id.id,body_blocks.block_id.block_type,body_blocks.block_id.data,body_blocks.block_id.fact_checked');
    if($r['status']!==200)errorResponse($r['status']);$record=$r['data']['data']??[];
    if(($record['status']??null)!=='draft'||!array_key_exists('owner_approved_at',$record)||$record['owner_approved_at']!==null)respond(409,['error'=>'Откройте новый черновик перед редактированием.']);
    $given=$input['blocks']??null;
    if(!is_array($given)||!array_is_list($given)||!$given||count($given)>80)respond(422,['error'=>'Некорректный состав блоков.']);
    $current=[];foreach(($record['body_blocks']??[]) as $map)$current[(int)$map['id']]=$map;
    $updates=[];$seen=[];$h1=null;
    foreach($given as $next){
        if(!is_array($next))respond(422,['error'=>'Некорректный блок.']);
        $mapId=(int)($next['map_id']??0);$map=$current[$mapId]??null;
        if(!$map||isset($seen[$mapId])||($map['block_id']['block_type']??null)!=='dom_fields')respond(409,['error'=>'Состав страницы изменился. Обновите её.']);$seen[$mapId]=true;
        $old=$map['block_id']['data']??null;$data=$next['data']??null;
        if(!is_array($old)||!is_array($data)||$old!==($next['before']??null))respond(409,['error'=>'Страницу изменил другой редактор. Ваш ввод сохранён на экране; обновите данные перед повтором.']);
        if(!editorValidDomData($old,$data))respond(422,['error'=>'Проверьте текст, ссылки и выбранные фотографии.']);
        if($old===$data)continue;
        foreach($data['fields'] as $i=>$f)if(preg_match('~/h1\[[0-9]+\]$~D',$f['node'])&&($old['fields'][$i]['value']??null)===($record['h1']??null))$h1=$f['value'];
        $updates[]=['id'=>$mapId,'block_id'=>['id'=>$map['block_id']['id'],'data'=>$data,'fact_checked'=>false]];
    }
    if(!$updates)respond(200,['ok'=>true,'message'=>'Изменений нет.']);
    $snapshot=editorSnapshot($id,'page_save');
    $patch=['body_blocks'=>['update'=>$updates]];if($h1!==null)$patch['h1']=$h1;
    // One nested Directus mutation: parent + all related blocks are transactional.
    $write=requestCms('PATCH','/items/content/'.$id,$patch);
    if($write['status']!==200)errorResponse($write['status']);
    $check=requestCms('GET','/items/content/'.$id.'?fields=body_blocks.id,body_blocks.block_id.data');
    $actual=[];foreach(($check['data']['data']['body_blocks']??[]) as $m)$actual[(int)$m['id']]=$m['block_id']['data']??null;
    foreach($updates as $u)if($check['status']!==200||($actual[$u['id']]??null)!==$u['block_id']['data'])respond(409,['error'=>'Запись принята, но её состав отличается от ожидаемого. Обновите материал перед повтором.']);
    unset($_SESSION['aeroventa_preview_item'],$_SESSION['aeroventa_preview_run_id'],$_SESSION['aeroventa_preview_source_sha']);
    respond(200,['ok'=>true,'snapshot'=>$snapshot,'message'=>'Все изменения страницы сохранены и проверены. Публичный сайт не изменён.']);
}
/** Only snapshots created by this editor are listed. No invented past history. */
function editorHistory(string $method,bool $restore=false): never {
    if(($restore&&$method!=='POST')||(!$restore&&$method!=='GET'))respond(405,['error'=>'Неверный метод']);
    if(!ownerAdmin())respond(403,['error'=>'Редакции доступны владельцу.']);
    if($restore)csrf();$input=$restore?body():$_GET;$id=safeId((string)($input['id']??''));
    $current=requestCms('GET','/items/content/'.$id.'?fields=*,body_blocks.id,body_blocks.sort,body_blocks.block_id.id,body_blocks.block_id.block_type,body_blocks.block_id.data,body_blocks.block_id.fact_checked');
    if($current['status']!==200)errorResponse($current['status']);$now=$current['data']['data']??[];
    $dir=dirname(__DIR__).'/private/.editor-history/'.$id;
    $key=(string)($input['revision']??'');
    if($key===''){
        if($restore)respond(422,['error'=>'Выберите редакцию.']);
        $items=[];
        foreach(glob($dir.'/*.json')?:[] as $file){
            if(is_link($file)||!is_file($file))continue;
            $saved=json_decode((string)file_get_contents($file),true);
            if(($saved['format']??null)!=='AEROVENTA_EDITOR_SNAPSHOT_V1'||($saved['record']['id']??null)!==$id)continue;
            $items[]=['revision'=>basename($file,'.json'),'date'=>$saved['captured_at'],'reason'=>$saved['reason']];
        }
        usort($items,static fn($a,$b)=>strcmp($b['revision'],$a['revision']));
        respond(200,['items'=>$items,'message'=>$items?'Снимки, сохранённые редактором перед изменениями.':'Сохранённых редакций пока нет. История начнётся с первого изменения в этом редакторе.']);
    }
    if(!preg_match('/^[0-9]{8}T[0-9]{6}Z-[a-f0-9]{16}$/D',$key))respond(400,['error'=>'Некорректная редакция.']);
    $file=$dir.'/'.$key.'.json';if(is_link($file)||!is_file($file))respond(404,['error'=>'Редакция не найдена.']);
    $snapshot=json_decode((string)file_get_contents($file),true,512,JSON_THROW_ON_ERROR);$old=$snapshot['record']??[];
    if(($snapshot['format']??null)!=='AEROVENTA_EDITOR_SNAPSHOT_V1'||($old['id']??null)!==$id||($old['path']??null)!==($now['path']??null))respond(409,['error'=>'Редакция относится к другому материалу или адресу.']);
    if(!$restore){
        $flatten=static function(array $record):array{
            $out=[];foreach(array_merge(array_keys(MAX_FIELD_LENGTH),['hero_file','og_image']) as $key)$out[$key]=$record[$key]??null;
            foreach(($record['body_blocks']??[]) as $map)foreach(($map['block_id']['data']['fields']??[]) as $field)$out['block:'.$field['key']]=$field['value']??null;
            return $out;
        };
        $a=$flatten($old);$b=$flatten($now);$diff=[];
        foreach(array_unique(array_merge(array_keys($a),array_keys($b))) as $field)if(($a[$field]??null)!==($b[$field]??null))$diff[]=['field'=>$field,'previous'=>$a[$field]??null,'current'=>$b[$field]??null];
        respond(200,['revision'=>$key,'date'=>$snapshot['captured_at'],'differences'=>$diff]);
    }
    if(($input['confirmation']??'')!=='ВОССТАНОВИТЬ В ЧЕРНОВИК')respond(422,['error'=>'Подтвердите восстановление.']);
    if(($now['status']??null)!=='draft'||!empty($now['owner_approved_at']))respond(409,['error'=>'Сначала откройте новый черновик принятой версии.']);
    // Only metadata and the same binding graph are restored here. Public artifacts
    // are independently restored through the existing production rollback.
    $currentMaps=[];foreach(($now['body_blocks']??[]) as $m)$currentMaps[(int)$m['id']]=$m;
    $savedMaps=$old['body_blocks']??[];$updates=[];
    if(count($savedMaps)!==count($currentMaps))respond(409,['error'=>'Состав связей изменился. Для этой редакции требуется отдельное восстановление связей; автоматическая подмена остановлена.']);
    foreach($savedMaps as $m){
        $actual=$currentMaps[(int)$m['id']]??null;
        if(!$actual||($m['block_id']['id']??null)!==($actual['block_id']['id']??null)||($m['block_id']['block_type']??null)!==($actual['block_id']['block_type']??null))respond(409,['error'=>'Связи редакции изменились. Автоматическое восстановление остановлено.']);
        // Files must still be available under this exact user's permissions.
        foreach(($m['block_id']['data']['fields']??[]) as $field)if(($field['kind']??'')==='media'&&preg_match('/^[a-f0-9-]{36}$/iD',(string)$field['value'])){
            $asset=requestCms('GET','/files/'.rawurlencode($field['value']).'?fields=id');
            if($asset['status']!==200)respond(409,['error'=>'Фотография прежней редакции недоступна. Восстановление остановлено.']);
        }
        $updates[]=['id'=>$m['id'],'sort'=>$m['sort'],'block_id'=>['id'=>$m['block_id']['id'],'data'=>$m['block_id']['data'],'fact_checked'=>false]];
    }
    $patch=[];foreach(array_merge(array_keys(MAX_FIELD_LENGTH),['hero_file','og_image','body_html','body_html_safety_status']) as $key)if(array_key_exists($key,$old))$patch[$key]=$old[$key];
    $patch['body_blocks']=['update'=>$updates];editorSnapshot($id,'before_restore');
    $write=requestCms('PATCH','/items/content/'.$id,$patch);if($write['status']!==200)errorResponse($write['status']);
    $verify=requestCms('GET','/items/content/'.$id.'?fields=*,body_blocks.id,body_blocks.sort,body_blocks.block_id.id,body_blocks.block_id.data');
    if($verify['status']!==200)respond(502,['error'=>'Восстановление принято, но результат не подтверждён. Обновите страницу.']);
    $restored=$verify['data']['data']??[];
    foreach($patch as $key=>$value)if($key!=='body_blocks'&&($restored[$key]??null)!==$value)respond(409,['error'=>'Результат восстановления отличается от ожидаемого. Обновите страницу.']);
    $restoredMaps=[];foreach(($restored['body_blocks']??[]) as $map)$restoredMaps[(int)$map['id']]=$map;
    foreach($updates as $m)if(($restoredMaps[(int)$m['id']]['sort']??null)!==$m['sort']||($restoredMaps[(int)$m['id']]['block_id']['data']??null)!==$m['block_id']['data'])respond(409,['error'=>'Связи или фотографии восстановлены не полностью. Обновите страницу.']);
    unset($_SESSION['aeroventa_preview_item'],$_SESSION['aeroventa_preview_run_id'],$_SESSION['aeroventa_preview_source_sha']);
    respond(200,['ok'=>true,'message'=>'Редакция восстановлена в черновик. Публичный сайт не изменён; проверьте текст и фотографии.']);
}
