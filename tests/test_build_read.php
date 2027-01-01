<?php
declare(strict_types=1);
define('AEROVENTA_EDITOR_ENTRY',true);
require __DIR__.'/../admin/aeroventa-admin/public_html/github-job-auth.php';
require __DIR__.'/../admin/aeroventa-admin/public_html/build-read.php';
function check(bool $pass,string $why):void {if(!$pass)throw new RuntimeException($why);}
check(avBuildReadAllowed('/items/content?fields=id,path&limit=1'),'content');
check(avBuildReadAllowed('/items/content_blocks?limit=1'),'blocks');
check(avBuildReadAllowed('/items/content_block_map?limit=1'),'block map');
check(avBuildReadAllowed('/items/content_categories?limit=1'),'categories');
check(avBuildReadAllowed('/items/content_category_map?limit=1'),'category map');
check(avBuildReadAllowed('/items/project_details?limit=1'),'projects');
check(avBuildReadAllowed('/items/service_details?limit=1'),'services');
check(avBuildReadAllowed('/items/site_settings?fields=id,site_name&limit=1'),'settings');
check(avBuildReadAllowed('/files?fields=id,type&limit=1'),'files');
check(avBuildReadAllowed('/files/14edc949-8489-45f6-92c8-738f19b32829?fields=id,type'),'file');
check(avBuildReadAllowed('/assets/14edc949-8489-45f6-92c8-738f19b32829'),'asset');
foreach(['/users?fields=id','/items/requests?limit=1','/items/publication_jobs?limit=1','/items/site_settings?fields=analytics_config','/items/site_settings?fields=*','/items/content/../users','/assets/not-a-uuid','https://cms.aeroventa.ru/items/content'] as $route)
    check(!avBuildReadAllowed($route),'denied '.$route);
$job=['source_sha'=>str_repeat('a',40),'created_at'=>time()-5,'run_id'=>52524556580];
$claims=(object)['iss'=>'https://token.actions.githubusercontent.com','aud'=>'https://admin.aeroventa.ru/build-cms-read','repository'=>'XandXander/aeroventa','repository_id'=>'1335822009','repository_owner_id'=>'178886134','ref'=>'refs/heads/aeroventa/hiend-seo-owner-recovery-2026-10-13','sha'=>$job['source_sha'],'workflow_ref'=>'XandXander/aeroventa/.github/workflows/pr12-cms-live-publish.yml@refs/heads/aeroventa/hiend-seo-owner-recovery-2026-10-13','event_name'=>'workflow_dispatch','iat'=>time(),'exp'=>time()+300,'run_id'=>'52524556580'];
avGithubClaims($claims,$job,'build-cms-read');
$src=file_get_contents(__DIR__.'/../admin/aeroventa-admin/public_html/build-read.php');
check(str_contains($src,"avVerifyGithubJob(\$job,'build-cms-read')")&&str_contains($src,'existing_reader_token')&&!str_contains($src,'cms.aeroventa.ru/admin'),'OIDC callback contract');
echo "BUILD_READ_SOURCE_FIXTURE_PASS collections=9 media=allowed protected=denied\n";
