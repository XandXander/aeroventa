<?php
declare(strict_types=1);
if(!defined('AEROVENTA_EDITOR_ENTRY')){http_response_code(404);exit;}
const AV_READER_USER='d2d63b18-4032-4ca9-aab5-581fdd1e7601';
const AV_READER_ROLE='d2d63b18-4032-4ca9-aab5-581fdd1e7602';
const AV_READER_POLICY='d2d63b18-4032-4ca9-aab5-581fdd1e7603';
spl_autoload_register(static function(string $class):void{
    $prefix='Firebase\\JWT\\';if(!str_starts_with($class,$prefix))return;
    $name=substr($class,strlen($prefix));
    if(!in_array($name,['JWT','JWK','Key','BeforeValidException','ExpiredException','SignatureInvalidException','JWTExceptionWithPayloadInterface'],true))return;
    require_once dirname(__DIR__).'/private/vendor/php-jwt/'.$name.'.php';
});
function avJobPath(string $nonce):string {
    if(!preg_match('/^[a-f0-9]{32}$/D',$nonce))respond(400,['error'=>'Некорректная операция']);
    return editorPrivateDirectory('.editor-jobs').'/'.$nonce.'.json';
}
function avWritePrivateJson(string $file,array $data):void {
    $bytes=json_encode($data,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES|JSON_THROW_ON_ERROR);$temp=$file.'.'.bin2hex(random_bytes(6));
    $h=fopen($temp,'x');if(!$h)throw new RuntimeException('Private operation cannot be saved');
    try{@chmod($temp,0600);if(fwrite($h,$bytes)!==strlen($bytes)||!fflush($h))throw new RuntimeException('Private operation incomplete');}finally{fclose($h);}
    if(!rename($temp,$file))throw new RuntimeException('Private operation activation failed');
}
function avGithubClaims(object $claims,array $job,string $purpose):void {
    $expected=['iss'=>'https://token.actions.githubusercontent.com','aud'=>'https://admin.aeroventa.ru/'.$purpose,
        'repository'=>'XandXander/aeroventa','repository_id'=>'1335822009','repository_owner_id'=>'178886134',
        'ref'=>'refs/heads/aeroventa/hiend-seo-owner-recovery-2026-10-13','sha'=>$job['source_sha'],
        'workflow_ref'=>'XandXander/aeroventa/.github/workflows/pr12-cms-live-publish.yml@refs/heads/aeroventa/hiend-seo-owner-recovery-2026-10-13','event_name'=>'workflow_dispatch'];
    foreach($expected as $key=>$value)if(($claims->$key??null)!==$value)throw new RuntimeException('Workflow identity denied');
    $now=time();if(!is_int($claims->iat??null)||!is_int($claims->exp??null)||$claims->iat<($job['created_at']-60)||$claims->iat>$now+30||$claims->exp>$now+900||$claims->exp<=$now||!preg_match('/^[1-9][0-9]{5,14}$/D',(string)($claims->run_id??'')))throw new RuntimeException('Workflow identity expired');
    if(isset($job['run_id'])&&$job['run_id']>0&&(string)$job['run_id']!==(string)$claims->run_id)throw new RuntimeException('Workflow operation mismatch');
}
function avGithubAuthHeader(array $server):string {
    $standard=$server['HTTP_AUTHORIZATION']??$server['REDIRECT_HTTP_AUTHORIZATION']??'';
    $forwarded=$server['HTTP_X_AEROVENTA_WORKFLOW_IDENTITY']??'';
    if(!is_string($standard)||!is_string($forwarded)||($standard!==''&&$forwarded!==''&&!hash_equals($standard,$forwarded)))throw new RuntimeException('Ambiguous workflow identity');
    return $standard!==''?$standard:$forwarded;
}
function avVerifyGithubJob(array $job,string $purpose):object {
    try{$auth=avGithubAuthHeader($_SERVER);}catch(Throwable $e){respond(403,['error'=>'Неверная подпись операции']);}
    if(!preg_match('/^Bearer ([A-Za-z0-9_.-]{100,12000})$/D',$auth,$m))respond(403,['error'=>'Требуется подписанная операция']);
    $jwt=$m[1];$parts=explode('.',$jwt);if(count($parts)!==3)respond(403,['error'=>'Неверная подпись операции']);
    $header=json_decode(base64_decode(strtr($parts[0],'-_','+/'),true)?:'',true);
    if(($header['alg']??null)!=='RS256'||!is_string($header['kid']??null)||strlen($header['kid'])>120)respond(403,['error'=>'Неподдерживаемая подпись']);
    $cache=editorPrivateDirectory('.editor-jobs').'/github-public-jwks.json';
    $keys=null;if(is_file($cache)&&!is_link($cache)&&filemtime($cache)>time()-300)$keys=json_decode((string)file_get_contents($cache),true);
    if(!is_array($keys)){
        $ch=curl_init('https://token.actions.githubusercontent.com/.well-known/jwks');$buffer='';
        curl_setopt_array($ch,[CURLOPT_FOLLOWLOCATION=>false,CURLOPT_CONNECTTIMEOUT=>5,CURLOPT_TIMEOUT=>12,CURLOPT_SSL_VERIFYPEER=>true,CURLOPT_SSL_VERIFYHOST=>2,CURLOPT_WRITEFUNCTION=>static function($c,string $part)use(&$buffer):int{if(strlen($buffer)+strlen($part)>65536)return 0;$buffer.=$part;return strlen($part);}]);
        $ok=curl_exec($ch);$status=(int)curl_getinfo($ch,CURLINFO_RESPONSE_CODE);curl_close($ch);
        if($ok===false||$status!==200)respond(503,['error'=>'Проверка подписи временно недоступна']);
        $keys=json_decode($buffer,true);if(!is_array($keys)||!is_array($keys['keys']??null))respond(503,['error'=>'Не получены ключи проверки подписи']);
        avWritePrivateJson($cache,$keys);
    }
    // Only GitHub's existing signing keys are trusted. No key supplied in the JWT is fetched.
    $keys['keys']=array_values(array_filter($keys['keys'],static fn($k)=>($k['kty']??null)==='RSA'&&($k['alg']??'RS256')==='RS256'));
    try{\Firebase\JWT\JWT::$leeway=30;$claims=\Firebase\JWT\JWT::decode($jwt,\Firebase\JWT\JWK::parseKeySet($keys,'RS256'));avGithubClaims($claims,$job,$purpose);return $claims;}
    catch(Throwable $e){respond(403,['error'=>'Подпись или область операции не подтверждена']);}
}
/** Use the SAME existing owner PHP session; refresh updates that session in place.
 * No owner token/session cookie is returned to GitHub. Logout revokes the grant. */
function avUseOwnerSession(array $job):void {
    $sid=(string)($job['owner_session']??'');if(!preg_match('/^[a-zA-Z0-9,-]{16,128}$/D',$sid))respond(403,['error'=>'Нет согласования владельца']);
    session_write_close();ini_set('session.use_cookies','0');header_remove('Set-Cookie');session_id($sid);session_start();
    if(!logged()||!ownerAdmin())respond(403,['error'=>'Согласование владельца отозвано']);
    $me=requestCms('GET','/users/me?fields=id');if($me['status']!==200||($me['data']['data']['id']??null)!==($job['owner_id']??null))respond(403,['error'=>'Владелец операции изменился']);
}
function avNewOwnerJob(string $operation,array $extra=[]):array {
    if(!ownerAdmin())respond(403,['error'=>'Операция доступна владельцу']);
    $me=requestCms('GET','/users/me?fields=id');if($me['status']!==200)errorResponse($me['status']);
    $config=releaseConfig();if(!$config)respond(503,['error'=>'Публикация не подключена']);
    $nonce=bin2hex(random_bytes(16));$job=['nonce'=>$nonce,'operation'=>$operation,'source_sha'=>ownerSourceSha($config),'owner_id'=>$me['data']['data']['id'],'owner_session'=>session_id(),'created_at'=>time(),'expires_at'=>time()+1800,'state'=>'PENDING']+$extra;
    avWritePrivateJson(avJobPath($nonce),$job);return $job;
}
function avReadJob(string $nonce,string $operation):array {
    $file=avJobPath($nonce);if(is_link($file)||!is_file($file))respond(404,['error'=>'Операция не найдена']);
    $job=json_decode((string)file_get_contents($file),true,512,JSON_THROW_ON_ERROR);
    if(($job['operation']??null)!==$operation||($job['expires_at']??0)<time()||($job['state']??null)!=='PENDING')respond(409,['error'=>'Операция истекла или уже завершена']);return $job;
}
