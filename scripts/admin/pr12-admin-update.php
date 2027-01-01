<?php
declare(strict_types=1);
/* One-shot installer for the EXISTING AEROVENTA admin. No CMS data mutation.
 * Pins the native-CI-verified artifact, source and both archive hashes.
 * Place only in aeroventa-admin/public_html; owner session + CSRF required.
 */
const INSTALL_SOURCE='233cb7db8fbbe5ca729ec44739fd4cb903cf3431';
const INSTALL_ARTIFACT=18148402139;
const INSTALL_OUTER_SHA='7134ef7897b1307f9a83c86355dd7304f36478f329ffd9f9b3ae517ff2b3541d';
const INSTALL_INNER_SHA='c4b41f4d2ff8248a52535ff77c9324f935c7792d00f486b144ea7177b87a2fbd';
function failInstall(string $message,int $code=503):never{http_response_code($code);header('Content-Type: text/plain; charset=utf-8');echo $message;exit;}
if(empty($_SERVER['HTTPS'])||$_SERVER['HTTPS']==='off')failInstall('HTTPS required',403);
header('Cache-Control: no-store');header('X-Robots-Tag: noindex, nofollow, noarchive');header('X-Frame-Options: DENY');header('X-Content-Type-Options: nosniff');header('Referrer-Policy: no-referrer');header("Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'");
ini_set('session.use_strict_mode','1');ini_set('session.use_only_cookies','1');session_name('av_editor_sid');session_start();
if(empty($_SESSION['access'])||empty($_SESSION['refresh'])||empty($_SESSION['csrf']))failInstall('Войдите в действующий редактор AEROVENTA.',401);
function installFetch(string $url,?string $auth=null,int $max=3000000):array{
    $ch=curl_init($url);$body='';$location='';$headers=['Accept: application/json'];if($auth!==null)$headers[]='Authorization: Bearer '.$auth;
    curl_setopt_array($ch,[CURLOPT_FOLLOWLOCATION=>false,CURLOPT_CONNECTTIMEOUT=>6,CURLOPT_TIMEOUT=>30,CURLOPT_SSL_VERIFYHOST=>2,CURLOPT_SSL_VERIFYPEER=>true,CURLOPT_HTTPHEADER=>$headers,CURLOPT_USERAGENT=>'AEROVENTA-Existing-Admin-Installer/1',CURLOPT_HEADERFUNCTION=>static function($c,string $line)use(&$location):int{if(stripos($line,'location:')===0)$location=trim(substr($line,9));return strlen($line);},CURLOPT_WRITEFUNCTION=>static function($c,string $part)use(&$body,$max):int{if(strlen($body)+strlen($part)>$max)return 0;$body.=$part;return strlen($part);}]);
    $ok=curl_exec($ch);$status=(int)curl_getinfo($ch,CURLINFO_RESPONSE_CODE);curl_close($ch);if($ok===false)throw new RuntimeException('Download unavailable');return [$status,$body,$location];
}
try{
    [$status,$raw]=installFetch('https://cms.aeroventa.ru/users/me?fields=id,policies.policy.admin_access,role.policies.policy.admin_access',(string)$_SESSION['access'],65536);
    if($status!==200)failInstall('Откройте редактор и обновите сессию владельца.',401);
    $me=json_decode($raw,true,32,JSON_THROW_ON_ERROR)['data']??[];$admin=false;
    foreach(array_merge($me['policies']??[],$me['role']['policies']??[]) as $p)if(($p['policy']['admin_access']??null)===true)$admin=true;
    if(!$admin)failInstall('Установка доступна только владельцу.',403);
    $root=dirname(__DIR__);$private=$root.'/private';$journal=$private.'/build4-install-233cb7db.json';
    if(is_file($journal)){header('Content-Type: text/plain; charset=utf-8');echo 'Комплект уже установлен. Повторной замены нет.';exit;}
    $csrf=htmlspecialchars((string)$_SESSION['csrf'],ENT_QUOTES,'UTF-8');
    if(($_SERVER['REQUEST_METHOD']??'GET')!=='POST'){header('Content-Type: text/html; charset=utf-8');echo '<!doctype html><meta name="viewport" content="width=device-width"><title>AEROVENTA — обновление редактора</title><main style="max-width:44rem;margin:3rem auto;font:18px/1.6 sans-serif"><h1>Обновление существующего редактора</h1><p>Проверенный комплект: 233cb7db. Заменяются только файлы админки. Содержимое Directus и публичный сайт не меняются.</p><p>Резервная копия до установки: AEROVENTA_ADMIN_BEFORE_BUILD4_20261229.zip, в папке админки вне public_html.</p><form method="post"><input type="hidden" name="csrf" value="'.$csrf.'"><button name="install" value="existing-admin-only">Установить проверенный комплект</button></form></main>';exit;}
    if(!is_string($_POST['csrf']??null)||!hash_equals((string)$_SESSION['csrf'],$_POST['csrf'])||($_POST['install']??'')!=='existing-admin-only')failInstall('Запрос не подтверждён.',403);
    set_time_limit(180);$lock=fopen($private.'/.build4-install.lock','c');if(!$lock||!flock($lock,LOCK_EX|LOCK_NB))failInstall('Установка уже выполняется.',409);
    if(is_file($journal))failInstall('Установка уже завершена.',409);
    if(!is_file($root.'/AEROVENTA_ADMIN_BEFORE_BUILD4_20261229.zip')||filesize($root.'/AEROVENTA_ADMIN_BEFORE_BUILD4_20261229.zip')<100000)failInstall('Резервная копия отсутствует. Замены нет.');
    $config=require $private.'/aeroventa-release-config.php';$token=$config['github_actions_token']??null;if(!is_string($token)||strlen($token)<20)failInstall('Штатный доступ установки недоступен.');
    [$status,$outer,$location]=installFetch('https://api.github.com/repos/XandXander/aeroventa/actions/artifacts/'.INSTALL_ARTIFACT.'/zip',$token);
    if($status===302){$u=parse_url($location);$host=$u['host']??'';if(($u['scheme']??'')!=='https'||isset($u['user'])||isset($u['pass'])||isset($u['port'])||!preg_match('/(?:^|\.)(?:blob\.core\.windows\.net|githubusercontent\.com)$/D',$host))throw new RuntimeException('Untrusted artifact location');[$status,$outer]=installFetch($location,null);}
    unset($token,$config);if($status!==200||!hash_equals(INSTALL_OUTER_SHA,hash('sha256',$outer)))throw new RuntimeException('Outer artifact hash mismatch');
    $work=$private.'/.build4-install-'.bin2hex(random_bytes(8));if(!mkdir($work,0700))throw new RuntimeException('Cannot stage package');
    file_put_contents($work.'/outer.zip',$outer,LOCK_EX);chmod($work.'/outer.zip',0600);$zip=new ZipArchive();if($zip->open($work.'/outer.zip')!==true||$zip->numFiles!==1||$zip->getNameIndex(0)!=='AEROVENTA_ADMIN_CANONICAL_INSTALL.zip')throw new RuntimeException('Unexpected outer artifact');$inner=$zip->getFromIndex(0);$zip->close();
    if(!is_string($inner)||!hash_equals(INSTALL_INNER_SHA,hash('sha256',$inner)))throw new RuntimeException('Installer hash mismatch');file_put_contents($work.'/install.zip',$inner,LOCK_EX);chmod($work.'/install.zip',0600);
    if($zip->open($work.'/install.zip')!==true)throw new RuntimeException('Cannot open installer');$manifest=json_decode((string)$zip->getFromName('MANIFEST_SHA256.json'),true,64,JSON_THROW_ON_ERROR);
    if(($manifest['source_sha']??null)!==INSTALL_SOURCE||count($manifest['files']??[])!==26||$zip->numFiles!==28)throw new RuntimeException('Installer source mismatch');
    $allowed=['public_html/.htaccess','public_html/index.php','public_html/release-bridge.php','public_html/reviewed-preview.php','public_html/baseline-import.php','public_html/cms-export.php','public_html/editor-state.php','public_html/github-job-auth.php','public_html/private-review.php','public_html/reader-repair.php','public_html/assets/app.js','public_html/assets/app.css','public_html/assets/logo-header-color.svg','public_html/assets/symbol-color.svg','private/accepted-site-cms-blueprint-v1.json','private/editor-catalog-v1.json','private/review-snapshot-fields-v1.json','private/vendor/php-jwt/LICENSE','private/vendor/php-jwt/VERSION.json'];
    foreach(['JWT','JWK','Key','BeforeValidException','ExpiredException','SignatureInvalidException','JWTExceptionWithPayloadInterface'] as $name)$allowed[]='private/vendor/php-jwt/'.$name.'.php';$seen=[];$payload=[];
    foreach($manifest['files'] as $row){$name=$row['path']??'';if(!in_array($name,$allowed,true)||isset($seen[$name]))throw new RuntimeException('Unexpected installer path');$seen[$name]=true;$bytes=$zip->getFromName($name);if(!is_string($bytes)||strlen($bytes)!==($row['bytes']??null)||!hash_equals($row['sha256']??'',hash('sha256',$bytes)))throw new RuntimeException('Installer payload hash mismatch');$payload[$name]=$bytes;}$zip->close();
    // Copy the current admin web root first, retaining any unrelated admin files.
    $next=$root.'/.build4-public-next-'.bin2hex(random_bytes(6));mkdir($next,0700);$count=0;$size=0;
    $it=new RecursiveIteratorIterator(new RecursiveDirectoryIterator(__DIR__,FilesystemIterator::SKIP_DOTS),RecursiveIteratorIterator::SELF_FIRST);
    foreach($it as $item){if($item->isLink())throw new RuntimeException('Admin symlink requires review');if(++$count>600)throw new RuntimeException('Unexpected admin tree');$rel=substr($item->getPathname(),strlen(__DIR__)+1);$dest=$next.'/'.$rel;if($item->isDir()){if(!is_dir($dest))mkdir($dest,0700,true);}else{$size+=$item->getSize();if($size>20000000)throw new RuntimeException('Unexpected admin size');if(!copy($item->getPathname(),$dest))throw new RuntimeException('Admin copy failed');chmod($dest,0600);}}
    foreach($payload as $name=>$bytes){$dest=str_starts_with($name,'public_html/')?$next.'/'.substr($name,12):$root.'/'.$name;
        $parent=dirname($dest);if(!is_dir($parent)&&!mkdir($parent,0700,true))throw new RuntimeException('Stage directory unavailable');
        if(is_link($dest))throw new RuntimeException('Unsafe target');$tmp=$dest.'.'.bin2hex(random_bytes(5));if(file_put_contents($tmp,$bytes,LOCK_EX)!==strlen($bytes))throw new RuntimeException('Stage write failed');chmod($tmp,0600);if(!rename($tmp,$dest))throw new RuntimeException('Stage activation failed');
    }
    $previous=$root.'/.build4-public-before-233cb7db';if(file_exists($previous))throw new RuntimeException('Rollback slot already exists');
    if(!rename(__DIR__,$previous))throw new RuntimeException('Cannot preserve previous admin');
    if(!rename($next,$root.'/public_html')){rename($previous,$root.'/public_html');throw new RuntimeException('Activation failed, old admin restored');}
    $receipt=['format'=>'AEROVENTA_ADMIN_INSTALL_RECEIPT_V1','source_sha'=>INSTALL_SOURCE,'artifact'=>INSTALL_ARTIFACT,'outer_sha256'=>INSTALL_OUTER_SHA,'installer_sha256'=>INSTALL_INNER_SHA,'installed_at'=>gmdate('c'),'files'=>count($payload),'public_html_rollback'=>$previous,'full_backup'=>'AEROVENTA_ADMIN_BEFORE_BUILD4_20261229.zip','cms_writes'=>0,'public_site_writes'=>0];
    if(file_put_contents($journal,json_encode($receipt,JSON_PRETTY_PRINT|JSON_UNESCAPED_SLASHES|JSON_THROW_ON_ERROR),LOCK_EX)===false)throw new RuntimeException('Receipt write failed');chmod($journal,0600);
    header('Content-Type: text/plain; charset=utf-8');echo 'Комплект установлен: 233cb7db. Файлов: 26. Предыдущая админка сохранена вне public_html. Изменений CMS и публичного сайта: 0. Откройте редактор и проверьте результат.';
}catch(Throwable $error){error_log('[AEROVENTA admin install] '.preg_replace('/[^a-zA-Z0-9 _.-]/','',substr($error->getMessage(),0,120)));failInstall('Установка не подтверждена. Требуется проверить журнал установки; публичный сайт и CMS не изменялись.');}
