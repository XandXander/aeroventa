<?php
declare(strict_types=1);
// Defensive source fixtures. No Directus/network access or production credentials.
define('AEROVENTA_EDITOR_ENTRY',true);
require __DIR__.'/../admin/aeroventa-admin/public_html/github-job-auth.php';
require __DIR__.'/../admin/aeroventa-admin/public_html/reader-repair.php';
require __DIR__.'/../admin/aeroventa-admin/public_html/private-review.php';
function check(bool $pass,string $why):void {if(!$pass)throw new RuntimeException($why);}
function denied(callable $call):void {try{$call();}catch(Throwable $e){return;}throw new RuntimeException('Expected denial');}
check(avGithubAuthHeader(['HTTP_AUTHORIZATION'=>'Bearer standard'])==='Bearer standard','Standard header');
check(avGithubAuthHeader(['HTTP_X_AEROVENTA_WORKFLOW_IDENTITY'=>'Bearer forwarded'])==='Bearer forwarded','CGI forwarded header');
check(avGithubAuthHeader(['REDIRECT_HTTP_AUTHORIZATION'=>'Bearer redirected'])==='Bearer redirected','Redirected header');
denied(fn()=>avGithubAuthHeader(['HTTP_AUTHORIZATION'=>'Bearer one','HTTP_X_AEROVENTA_WORKFLOW_IDENTITY'=>'Bearer two']));
$job=['source_sha'=>str_repeat('a',40),'created_at'=>time()-5,'run_id'=>52524556580];
$claims=(object)['iss'=>'https://token.actions.githubusercontent.com','aud'=>'https://admin.aeroventa.ru/build-reader-recovery','repository'=>'XandXander/aeroventa','repository_id'=>'1335822009','repository_owner_id'=>'178886134','ref'=>'refs/heads/aeroventa/hiend-seo-owner-recovery-2026-10-13','sha'=>$job['source_sha'],'workflow_ref'=>'XandXander/aeroventa/.github/workflows/pr12-cms-live-publish.yml@refs/heads/aeroventa/hiend-seo-owner-recovery-2026-10-13','event_name'=>'workflow_dispatch','iat'=>time(),'exp'=>time()+300,'run_id'=>'52524556580'];
avGithubClaims($claims,$job,'build-reader-recovery');
foreach(['iss','aud','repository','repository_id','repository_owner_id','ref','sha','workflow_ref','event_name','run_id'] as $key){$bad=clone $claims;$bad->$key='wrong';denied(fn()=>avGithubClaims($bad,$job,'build-reader-recovery'));}
foreach(['iat'=>time()-3600,'exp'=>time()-1] as $key=>$value){$bad=clone $claims;$bad->$key=$value;denied(fn()=>avGithubClaims($bad,$job,'build-reader-recovery'));}
$rows=avReaderPermissions();check(count($rows)===9,'Scope count');$names=[];foreach($rows as $row){check($row['action']==='read'&&$row['policy']===AV_READER_POLICY,'Privileged action/policy');$names[]=$row['collection'];}
foreach(['requests','publication_jobs','directus_users','directus_roles','directus_policies','directus_permissions'] as $name)check(!in_array($name,$names,true),'Forbidden collection');
$settings=array_values(array_filter($rows,fn($x)=>$x['collection']==='site_settings'))[0];check(!in_array('*',$settings['fields'],true)&&!in_array('analytics_config',$settings['fields'],true),'Settings secret scope');
$files=array_values(array_filter($rows,fn($x)=>$x['collection']==='directus_files'))[0];check($files['permissions']['type']['_in']===['image/jpeg','image/png','image/webp','image/avif'],'Media scope');
$normalized=avReaderExpectedNormalized();check(count($normalized)===9&&$normalized['directus_files']['permissions']['type']['_in']===['image/jpeg','image/png','image/webp','image/avif'],'Normalized exact READ contract');
check(count(avReaderPositiveRoutes())===9&&str_contains(avReaderPositiveRoutes()['project_details'],'fields=id%2Ccontent_id%2Cgallery'),'Positive route fields');
$src=file_get_contents(__DIR__.'/../admin/aeroventa-admin/public_html/reader-repair.php');
check(str_contains($src,'fields=collection,action,fields,permissions')&&str_contains($src,'analytics_config')&&str_contains($src,'application/pdf'),'Exact permission and negative readback');
check(str_contains($src,"'role'=>AV_READER_ROLE,'token'=>\$token]")&&!str_contains($src,"'email'=>null")&&!str_contains($src,"'password'=>null"),'Directus 12.1.1 user create omits null email/password');
// Standard JWT library: actual RSA signature, tamper denial, wrong-key denial.
$key=openssl_pkey_new(['private_key_bits'=>2048,'private_key_type'=>OPENSSL_KEYTYPE_RSA]);check($key!==false,'RSA fixture key');openssl_pkey_export($key,$pem);$pub=openssl_pkey_get_details($key)['key'];
$jwt=\Firebase\JWT\JWT::encode((array)$claims,$pem,'RS256');$verified=\Firebase\JWT\JWT::decode($jwt,new \Firebase\JWT\Key($pub,'RS256'));avGithubClaims($verified,$job,'build-reader-recovery');
$parts=explode('.',$jwt);$payload=json_decode(base64_decode(strtr($parts[1],'-_','+/')),true);$payload['sha']=str_repeat('b',40);$parts[1]=rtrim(strtr(base64_encode(json_encode($payload)),'+/','-_'),'=');denied(fn()=>\Firebase\JWT\JWT::decode(implode('.',$parts),new \Firebase\JWT\Key($pub,'RS256')));
// Same key bytes are an isolated dummy fixture, never a new service credential.
$secret='source-fixture-only-never-production';$source=str_repeat('a',40);$plain='PK'.str_repeat('fixture',30);$salt=random_bytes(16);$iv=random_bytes(12);$derived=hash_hkdf('sha256',$secret,32,'AEROVENTA/private-reviewed-artifact/v1',$salt);$cipher=openssl_encrypt($plain,'aes-256-gcm',$derived,OPENSSL_RAW_DATA,$iv,$tag,'AEROVENTA_PRIVATE_REVIEW_ENVELOPE_V1'."\n".$source);
$envelope=json_encode(['format'=>'AEROVENTA_PRIVATE_REVIEW_ENVELOPE_V1','source_sha'=>$source,'salt'=>base64_encode($salt),'iv'=>base64_encode($iv),'tag'=>base64_encode($tag),'ciphertext'=>base64_encode($cipher)]);
check(avOpenPrivateReview($envelope,$secret,$source)===$plain,'Encrypted artifact roundtrip');denied(fn()=>avOpenPrivateReview($envelope,'wrong',$source));denied(fn()=>avOpenPrivateReview($envelope,$secret,str_repeat('b',40)));
echo "READER_RECOVERY_SOURCE_FIXTURE_PASS claims=13 signature=tamper-denied scope=9/read-only protected=denied private-artifact=authenticated\n";
