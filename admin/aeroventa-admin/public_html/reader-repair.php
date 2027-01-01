<?php
declare(strict_types=1);
if(!defined('AEROVENTA_EDITOR_ENTRY')){http_response_code(404);exit;}
function avReaderActorQueries():array {
    // Directus deliberately returns 403 for a missing item; never treat 403 as absence.
    $out=[];foreach(['/users'=>AV_READER_USER,'/roles'=>AV_READER_ROLE,'/policies'=>AV_READER_POLICY] as $root=>$id){
        $out[]=$root.'?'.http_build_query(['filter'=>['id'=>['_eq'=>$id]],'fields'=>'id','limit'=>2],'','&',PHP_QUERY_RFC3986);
    }return $out;
}
function avReaderPermissions():array {
    $scope=['content'=>['*'],'content_blocks'=>['*'],'content_block_map'=>['*'],
        'content_categories'=>['*'],'content_category_map'=>['*'],
        'project_details'=>['id','content_id','gallery'],'service_details'=>['id','content_id'],
        'directus_files'=>['id','type','filesize','filename_download','title','description','uploaded_on','width','height','folder'],
        'site_settings'=>['id','company_display_name','primary_business','phone','email','service_region','default_seo_title','default_seo_description','default_og_image','privacy_path','offer_path']];
    $out=[];foreach($scope as $collection=>$fields)$out[]=['policy'=>AV_READER_POLICY,'collection'=>$collection,'action'=>'read','fields'=>$fields,
        'permissions'=>$collection==='directus_files'?['type'=>['_in'=>['image/jpeg','image/png','image/webp','image/avif']]]:new stdClass()];return $out;
}
function avReaderNormalizePermission(array $row):array {
    $fields=$row['fields']??[];
    if(is_string($fields))$fields=array_values(array_filter(array_map('trim',explode(',',$fields)),static fn($x)=>$x!==''));
    if(!is_array($fields))$fields=[];
    $fields=array_values($fields);sort($fields);
    $perm=$row['permissions']??[];
    if($perm instanceof stdClass)$perm=[];
    if(!is_array($perm))$perm=[];
    return ['collection'=>$row['collection']??null,'action'=>$row['action']??null,'fields'=>$fields,'permissions'=>$perm];
}
function avReaderExpectedNormalized():array {
    $out=[];foreach(avReaderPermissions() as $row)$out[$row['collection']]=avReaderNormalizePermission($row);
    ksort($out);return $out;
}
function avReaderPositiveRoutes():array {
    $routes=[];
    foreach(avReaderPermissions() as $row){
        $collection=$row['collection'];$fields=implode(',',$row['fields']);
        $root=$collection==='directus_files'?'/files':'/items/'.$collection;
        $routes[$collection]=$root.'?'.http_build_query(['fields'=>$fields,'limit'=>1],'','&',PHP_QUERY_RFC3986);
    }return $routes;
}
function avReaderRepairStatus():never {
    if(!ownerAdmin())respond(403,['error'=>'Настройка доступна владельцу']);
    $nonce=(string)($_SESSION['av_reader_repair_nonce']??'');
    if(!preg_match('/^[a-f0-9]{32}$/D',$nonce))respond(200,['state'=>'ABSENT','message'=>'Настройка ещё не запускалась в этой сессии.']);
    $file=avJobPath($nonce);if(!is_file($file)||is_link($file))respond(404,['error'=>'Операция не найдена']);
    $job=json_decode((string)file_get_contents($file),true,512,JSON_THROW_ON_ERROR);$state=$job['state']??'UNKNOWN';
    $messages=['PENDING'=>'Ожидается защищённое выполнение настройки.','REPAIRING'=>'Проверяются права служебного чтения.','COMPLETE'=>'Чтение восстановлено. Запись, заявки, управление пользователями и вход в системную панель запрещены.','FAILED_ROLLED_BACK'=>'Настройка не подтверждена; созданные объекты удалены.','FAILED_ROLLBACK_REQUIRED'=>'Требуется завершить откат только созданных служебных объектов.'];
    respond(200,['state'=>$state,'verified'=>$job['verified']??null,'failure'=>$job['failure']??null,'message'=>$messages[$state]??'Состояние требует проверки.']);
}
function avReaderRepairStart(string $method):never {
    if($method!=='POST')respond(405,['error'=>'Неверный метод']);csrf();
    if((body()['owner_confirmation']??'')!=='ВОССТАНОВИТЬ ТОЛЬКО ЧТЕНИЕ')respond(422,['error'=>'Подтвердите восстановление только чтения']);
    if(!ownerAdmin())respond(403,['error'=>'Настройка доступна владельцу']);
    editorMutationLock(AV_READER_USER);
    foreach(avReaderActorQueries() as $route){
        $r=requestCms('GET',$route);
        if($r['status']!==200)errorResponse($r['status']);
        $rows=$r['data']['data']??null;
        if(!is_array($rows)||!array_is_list($rows))respond(502,['error'=>'Некорректный ответ проверки служебной учётной записи. Изменений нет.']);
        if($rows!==[])respond(409,['error'=>'Идентификатор настройки уже занят. Существующие права не перезаписаны.']);
    }
    $job=avNewOwnerJob('reader-repair');$config=releaseConfig();
    $r=githubCall('POST','/repos/XandXander/aeroventa/actions/workflows/pr12-cms-live-publish.yml/dispatches',[
        'ref'=>'aeroventa/hiend-seo-owner-recovery-2026-10-13','return_run_details'=>true,'inputs'=>['approved_paths'=>'/','go_live'=>'false','confirm_source_sha'=>$job['source_sha'],'repair_nonce'=>$job['nonce']]],$config);
    if(!in_array($r['status'],[200,204],true))respond(502,['error'=>'Запуск защищённой настройки не принят. Данные и права не изменены.']);
    if(!empty($r['data']['workflow_run_id'])){$job['run_id']=(int)$r['data']['workflow_run_id'];avWritePrivateJson(avJobPath($job['nonce']),$job);}
    $_SESSION['av_reader_repair_nonce']=$job['nonce'];
    respond(202,['accepted'=>true,'message'=>'Восстанавливается только чтение сборки. Содержимое и действующий сайт не меняются.']);
}
function avReaderRepairCallback(string $method):never {
    if($method!=='POST')respond(405,['error'=>'Метод запрещён']);set_time_limit(180);$input=body();$nonce=(string)($input['nonce']??'');$job=avReadJob($nonce,'reader-repair');
    $claims=avVerifyGithubJob($job,'build-reader-recovery');editorMutationLock(AV_READER_USER);avUseOwnerSession($job);
    if(!refresh())respond(401,['error'=>'Требуется действующая сессия владельца']);
    $token=$input['existing_reader_token']??null;
    if(!is_string($token)||strlen($token)<20||strlen($token)>2048||preg_match('/[\x00-\x20\x7f]/',$token))respond(422,['error'=>'Существующий ключ сборки недоступен']);
    $auth=(string)$_SESSION['access'];$created=[];$receipts=[];$failure=[];
    $call=static function(string $method,string $route,?array $body=null)use($auth,&$failure):array{
        $failure=['stage'=>$method.' '.(parse_url($route,PHP_URL_PATH)?:'unknown')];
        $r=cms($method,$route,$body,$auth);if(!in_array($r['status'],[200,201,204],true)){
            $failure['http_status']=(int)$r['status'];$e=$r['data']['errors'][0]['extensions']??[];
            foreach(['code','field','type'] as $key){$v=$e[$key]??null;if(is_string($v)&&preg_match('/^[a-zA-Z0-9_.-]{1,80}$/D',$v))$failure['api_'.$key]=$v;}
            throw new RuntimeException('Reader setup API HTTP '.(int)$r['status']);
        }$failure=[];return $r;
    };
    // Recheck precise IDs immediately before any write. Do not alter an existing actor.
    foreach(avReaderActorQueries() as $route){$r=cms('GET',$route,null,$auth);if($r['status']!==200||($r['data']['data']??null)!==[])respond(409,['error'=>'Состояние настройки изменилось или недоступно; существующие права не перезаписаны']);}
    $job['run_id']=(int)$claims->run_id;$job['state']='REPAIRING';$job['created_ids']=[];avWritePrivateJson(avJobPath($nonce),$job);
    try{
        $call('POST','/policies',['id'=>AV_READER_POLICY,'name'=>'AEROVENTA Build Reader','admin_access'=>false,'app_access'=>false]);$created[]='/policies/'.AV_READER_POLICY;
        $call('POST','/roles',['id'=>AV_READER_ROLE,'name'=>'AEROVENTA Build Reader','policies'=>[['policy'=>AV_READER_POLICY]]]);$created[]='/roles/'.AV_READER_ROLE;
        $permissions=$call('POST','/permissions',avReaderPermissions());
        foreach(($permissions['data']['data']??[]) as $p){if(isset($p['id']))$receipts[]=$p['id'];}
        // Directus 12.1.1 UsersService.createOne validates email whenever the key is present, including null.
        $call('POST','/users',['id'=>AV_READER_USER,'first_name'=>'AEROVENTA Build Reader','status'=>'active','role'=>AV_READER_ROLE,'token'=>$token]);$created[]='/users/'.AV_READER_USER;
        $read=cms('GET','/items/content?fields=id,title&limit=100',null,$token);$files=cms('GET','/files?fields=id,type&limit=100',null,$token);
        if($read['status']!==200||!is_array($read['data']['data']??null)||count($read['data']['data'])<49||$files['status']!==200||count($files['data']['data']??[])<98)throw new RuntimeException('Reader required content/media access not confirmed');
        foreach(avReaderPositiveRoutes() as $collection=>$route){$one=cms('GET',$route,null,$token);if($one['status']!==200||!array_key_exists('data',$one['data']??[]))throw new RuntimeException('Reader required collection read not confirmed');}
        foreach(['/users?fields=id&limit=1','/roles?fields=id&limit=1','/policies?fields=id&limit=1','/permissions?fields=id&limit=1','/items/requests?fields=id&limit=1','/items/publication_jobs?fields=id&limit=1','/items/site_settings?fields=analytics_config&limit=1'] as $route){if(cms('GET',$route,null,$token)['status']!==403)throw new RuntimeException('Reader forbidden collection was accessible');}
        $pdf=cms('GET','/files?fields=id,type&filter[type][_eq]=application/pdf&limit=1',null,$token);
        if(!(($pdf['status']===403)||($pdf['status']===200&&($pdf['data']['data']??null)==[])))throw new RuntimeException('Reader non-image media was accessible');
        $first=$read['data']['data'][0];
        // A same-value probe must be denied. No changed content is submitted.
        if(cms('PATCH','/items/content/'.rawurlencode($first['id']),['title'=>$first['title']],$token)['status']!==403)throw new RuntimeException('Reader write denial not confirmed');
        $p=$call('GET','/permissions?filter[policy][_eq]='.AV_READER_POLICY.'&fields=collection,action,fields,permissions&limit=100');
        $actual=[];foreach(($p['data']['data']??[]) as $row)$actual[$row['collection']??'']=avReaderNormalizePermission($row);
        ksort($actual);if($actual!==avReaderExpectedNormalized())throw new RuntimeException('Reader scope readback mismatch');
        $user=$call('GET','/users/'.AV_READER_USER.'?fields=id,role.id,role.policies.policy.id,role.policies.policy.admin_access,role.policies.policy.app_access');
        if(($user['data']['data']['role']['id']??null)!==AV_READER_ROLE)throw new RuntimeException('Reader role mismatch');
        $policies=$user['data']['data']['role']['policies']??[];
        if(count($policies)!==1||($policies[0]['policy']['id']??null)!==AV_READER_POLICY||($policies[0]['policy']['admin_access']??null)!==false||($policies[0]['policy']['app_access']??null)!==false)throw new RuntimeException('Reader privileged policy detected');
        $job['state']='COMPLETE';$job['verified']=['content_read'=>count($read['data']['data']),'images_read'=>count($files['data']['data']),'permission_rows'=>9,'collections_verified'=>9,'fields_match'=>true,'mime_filter'=>true,'write_denied'=>true,'users_roles_requests_jobs_denied'=>true,'studio_access'=>false,'new_secret_generated'=>false];
        unset($job['owner_session']);$job['completed_at']=time();$job['created_ids']=$created;$job['permission_ids']=$receipts;avWritePrivateJson(avJobPath($nonce),$job);
        respond(200,['ok'=>true,'verified'=>$job['verified']]);
    }catch(Throwable $error){
        // Exact, preflight-missing IDs only. Existing administrator and content are untouched.
        $cleanup=true;foreach(array_reverse($created) as $route){try{$r=cms('DELETE',$route,null,$auth);if(!in_array($r['status'],[204,200,404],true))$cleanup=false;}catch(Throwable $e){$cleanup=false;}}
        $job['state']=$cleanup?'FAILED_ROLLED_BACK':'FAILED_ROLLBACK_REQUIRED';$job['created_ids']=$created;$job['permission_ids']=$receipts;$job['failure']=$failure;unset($job['owner_session']);avWritePrivateJson(avJobPath($nonce),$job);
        error_log('[AEROVENTA Reader recovery] '.preg_replace('/[^a-zA-Z0-9 _.-]/','',substr($error->getMessage(),0,120)));
        respond(502,['failure'=>$failure,'error'=>$cleanup?'Настройка не подтверждена; созданные объекты удалены. Содержимое не менялось.':'Настройка не подтверждена; требуется завершить откат только созданных объектов. Содержимое не менялось.']);
    }
}
