<?php
declare(strict_types=1);
if(!defined('AEROVENTA_EDITOR_ENTRY')){http_response_code(404);exit;}
function avReaderSecret():string {
    if(!ownerAdmin())respond(403,['error'=>'Предпросмотр доступен владельцу']);
    $r=requestCms('GET','/users/'.AV_READER_USER.'?fields=id,status,token');
    $token=$r['data']['data']['token']??null;
    if($r['status']!==200||($r['data']['data']['status']??null)!=='active'||!is_string($token)||strlen($token)<20||strlen($token)>2048)respond(503,['error'=>'Служебное чтение сборки ещё не восстановлено']);return $token;
}
function avOpenPrivateReview(string $raw,string $secret,string $source):string {
    if(strlen($raw)>78000000)throw new RuntimeException('Private artifact too large');$data=json_decode($raw,true,32,JSON_THROW_ON_ERROR);
    if(($data['format']??null)!=='AEROVENTA_PRIVATE_REVIEW_ENVELOPE_V1'||($data['source_sha']??null)!==$source)throw new RuntimeException('Private artifact source mismatch');
    $salt=base64_decode($data['salt']??'',true);$iv=base64_decode($data['iv']??'',true);$tag=base64_decode($data['tag']??'',true);$cipher=base64_decode($data['ciphertext']??'',true);
    if(!is_string($salt)||strlen($salt)!==16||!is_string($iv)||strlen($iv)!==12||!is_string($tag)||strlen($tag)!==16||!is_string($cipher)||strlen($cipher)<100||strlen($cipher)>55000000)throw new RuntimeException('Invalid private artifact envelope');
    $key=hash_hkdf('sha256',$secret,32,'AEROVENTA/private-reviewed-artifact/v1',$salt);
    $plain=openssl_decrypt($cipher,'aes-256-gcm',$key,OPENSSL_RAW_DATA,$iv,$tag,'AEROVENTA_PRIVATE_REVIEW_ENVELOPE_V1'."\n".$source);
    if(function_exists('sodium_memzero'))sodium_memzero($key);unset($key);
    if(!is_string($plain)||substr($plain,0,2)!=='PK')throw new RuntimeException('Private artifact authentication failed');return $plain;
}
function avStableJsonValue(mixed $value):mixed {
    if(is_array($value))return array_map('avStableJsonValue',$value);
    if(is_object($value)){$properties=get_object_vars($value);ksort($properties,SORT_STRING);$out=new stdClass();foreach($properties as $k=>$v)$out->$k=avStableJsonValue($v);return $out;}return $value;
}
function avContentDigest(object $record):string {
    unset($record->status,$record->owner_approved_at);
    if(is_array($record->body_blocks??null)){usort($record->body_blocks,static fn($a,$b)=>(($a->sort??0)<=>($b->sort??0))?:strcmp($a->block_id->id??'',$b->block_id->id??''));foreach($record->body_blocks as $map)if(is_object($map->block_id??null))unset($map->block_id->fact_checked);}
    return hash('sha256',json_encode(avStableJsonValue($record),JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES|JSON_UNESCAPED_LINE_TERMINATORS|JSON_THROW_ON_ERROR));
}
function avCurrentDigest(string $id):string {
    $fields=json_decode((string)file_get_contents(dirname(__DIR__).'/private/review-snapshot-fields-v1.json'),true,512,JSON_THROW_ON_ERROR);
    $r=requestCms('GET','/items/content/'.$id.'?fields='.rawurlencode(implode(',',$fields)));
    if($r['status']!==200)errorResponse($r['status']);$object=json_decode($r['raw']??'');
    if(!is_object($object->data??null))throw new RuntimeException('Snapshot representation unavailable');return avContentDigest($object->data);
}
function avAssertReviewedState(string $id,int $run,array $config,string $source):array {
    $zip=new ZipArchive();if($zip->open(reviewedZip($config,$run))!==true)throw new RuntimeException('Review archive unavailable');
    try{$manifest=json_decode((string)$zip->getFromName('manifest.json'),true,512,JSON_THROW_ON_ERROR);$lock=json_decode((string)$zip->getFromName('cms-approved-lock.json'),true,512,JSON_THROW_ON_ERROR);
        if(($manifest['source_sha']??null)!==$source||($lock['source_sha']??null)!==$source||($lock['format']??null)!=='AEROVENTA_APPROVED_CMS_SNAPSHOT_V2')respond(409,['error'=>'Предпросмотр относится к другой версии редактора']);
        $record=null;foreach($lock['records']??[] as $item)if(($item['id']??null)===$id)$record=$item;
        if(!$record||!hash_equals((string)$record['digest'],avCurrentDigest($id)))respond(409,['error'=>'Черновик изменён после сборки. Подготовьте новый предпросмотр.']);return $manifest;
    }finally{$zip->close();}
}
