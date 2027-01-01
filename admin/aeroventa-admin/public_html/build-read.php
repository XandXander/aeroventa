<?php
declare(strict_types=1);
if(!defined('AEROVENTA_EDITOR_ENTRY')){http_response_code(404);exit;}
/** Closed GitHub-to-Beget CMS reader. No public CMS API and no new keys. */
function avBuildReadAllowed(string $route):bool {
    if($route===''||strlen($route)>1800||$route[0]!=='/'||str_contains($route,'..')||str_contains($route,'//')||str_contains($route,'#')||preg_match('/[\x00-\x20\x7f]/',$route))return false;
    $path=parse_url($route,PHP_URL_PATH);$query=(string)(parse_url($route,PHP_URL_QUERY)??'');
    if(!is_string($path)||parse_url($route,PHP_URL_SCHEME)!==null)return false;
    if(str_contains(strtolower($query),'analytics_config'))return false;
    if(preg_match('#^/items/(content|content_blocks|content_block_map|content_categories|content_category_map|project_details|service_details|site_settings)$#D',$path)){
        if($path==='/items/site_settings'&&preg_match('/(?:^|&)fields=\*(?:&|$)/',$query))return false;
        return true;
    }
    if($path==='/files'||preg_match('#^/files/[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$#Di',$path))return true;
    return (bool)preg_match('#^/assets/[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$#Di',$path);
}
function avReadBuildJob(string $nonce):array {
    $file=avJobPath($nonce);if(is_link($file)||!is_file($file))respond(404,['error'=>'Операция не найдена']);
    $job=json_decode((string)file_get_contents($file),true,512,JSON_THROW_ON_ERROR);
    if(($job['operation']??null)!=='build-cms-read'||($job['expires_at']??0)<time()||($job['state']??null)!=='BUILDING')respond(409,['error'=>'Операция истекла или уже завершена']);
    return $job;
}
function avBindBuildRun(array $job,object $claims):array {
    $run=(string)($claims->run_id??'');
    if(isset($job['run_id'])&&(int)$job['run_id']>0){if((string)$job['run_id']!==$run)respond(403,['error'=>'Workflow operation mismatch']);return $job;}
    $job['run_id']=(int)$run;avWritePrivateJson(avJobPath($job['nonce']),$job);return $job;
}
function avBuildReadCms(string $route,string $token):array {
    $binary=str_starts_with($route,'/assets/');$raw='';$type='';
    $ch=curl_init(CMS_URL.$route);
    curl_setopt_array($ch,[CURLOPT_CUSTOMREQUEST=>'GET',CURLOPT_FOLLOWLOCATION=>false,CURLOPT_CONNECTTIMEOUT=>5,CURLOPT_TIMEOUT=>$binary?25:18,CURLOPT_SSL_VERIFYPEER=>true,CURLOPT_SSL_VERIFYHOST=>2,CURLOPT_HTTPHEADER=>['Accept: '.($binary?'image/*':'application/json'),'Authorization: Bearer '.$token],CURLOPT_HEADERFUNCTION=>static function($c,string $line)use(&$type):int{if(stripos($line,'content-type:')===0)$type=trim(substr($line,13));return strlen($line);},CURLOPT_WRITEFUNCTION=>static function($c,string $part)use(&$raw,$binary):int{if(strlen($raw)+strlen($part)>($binary?18874368:4000000))return 0;$raw.=$part;return strlen($part);}]);
    $ok=curl_exec($ch);$status=(int)curl_getinfo($ch,CURLINFO_RESPONSE_CODE);curl_close($ch);
    if($ok===false)respond(502,['error'=>'Закрытое чтение CMS недоступно']);
    return ['status'=>$status,'type'=>$type,'raw'=>$raw,'binary'=>$binary];
}
function avBuildReadCallback(string $method):never {
    if($method!=='POST')respond(405,['error'=>'Метод запрещён']);
    $input=body();$nonce=(string)($input['nonce']??'');$token=(string)($input['existing_reader_token']??'');$route=(string)($input['route']??'');
    if(!preg_match('/^[A-Za-z0-9._~+\/=-]{20,2048}$/D',$token)||preg_match('/[\x00-\x20\x7f]/',$token))respond(400,['error'=>'Существующий ключ чтения не передан']);
    if(!avBuildReadAllowed($route))respond(403,['error'=>'Маршрут сборки запрещён']);
    $job=avReadBuildJob($nonce);$claims=avVerifyGithubJob($job,'build-cms-read');$job=avBindBuildRun($job,$claims);avUseOwnerSession($job);
    $result=avBuildReadCms($route,$token);
    if($result['binary']){
        if($result['status']!==200)respond($result['status']===403?403:502,['error'=>'Изображение недоступно']);
        $mime=strtolower(trim(explode(';',$result['type'])[0]));
        if(!in_array($mime,['image/jpeg','image/png','image/webp','image/avif'],true))respond(415,['error'=>'Тип изображения запрещён']);
        header('Content-Type: '.$mime);header('Cache-Control: no-store');header('X-Robots-Tag: noindex, nofollow');
        echo $result['raw'];exit;
    }
    http_response_code($result['status']>0?$result['status']:502);
    header('Content-Type: application/json; charset=UTF-8');header('Cache-Control: no-store');
    echo $result['raw']!==''?$result['raw']:'{"errors":[{"message":"empty"}]}';exit;
}
function avStartBuildReadJob(array $config,string $path,bool $draft):array {
    $job=avNewOwnerJob('build-cms-read',['path'=>$path,'draft'=>$draft,'state'=>'BUILDING']);
    $job['state']='BUILDING';$job['expires_at']=time()+3600;avWritePrivateJson(avJobPath($job['nonce']),$job);
    return $job;
}
function previewItem(string $id):array {
    $fields='id,path,status,owner_approved_at,robots_index,sitemap_include,title,h1,excerpt,seo_title,seo_description,body_html,body_html_safety_status';
    $r=requestCms('GET','/items/content/'.rawurlencode($id).'?fields='.$fields);
    if($r['status']!==200)errorResponse($r['status']);
    $item=$r['data']['data']??[];
    $draft=is_array($item)&&($item['status']??'')==='draft'&&($item['owner_approved_at']??null)===null;
    $approved=is_array($item)&&($item['status']??'')==='published'&&!empty($item['owner_approved_at']);
    if(!$draft&&!$approved)respond(409,['error'=>'Для предпросмотра нужен сохранённый черновик или утверждённая редакция']);
    if(!is_string($item['path']??null)||!preg_match('#^/(?:[a-z0-9-]+/)*$#D',$item['path']))respond(409,['error'=>'Небезопасный адрес материала']);
    if(empty($item['h1'])||empty($item['seo_title']))respond(409,['error'=>'Недостаточно SEO и H1 для предпросмотра']);
    if(!empty($item['body_html'])&&($item['body_html_safety_status']??'')!=='reviewed_safe')respond(409,['error'=>'Основной текст не прошёл проверку безопасности']);
    $item['draft_candidate']=$draft;return $item;
}
