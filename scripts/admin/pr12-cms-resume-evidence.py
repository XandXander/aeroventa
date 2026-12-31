#!/usr/bin/python3
"""Read existing failed CMS transaction only. No create/start/update/commit/config writes."""
import base64, hashlib, json, os, re, runpy, socket, subprocess, sys
from pathlib import Path
from urllib.parse import quote
BASE=Path('/srv/recovery/evidence')
EXPECTED_HELPER='4afdf931995373472fdb3d5d5bfbee6765575ad6ef31a6144824b79c62e218ae'
def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def show(name,value):print(name+' '+json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')),flush=True)
def attempt(name,fn):
    try:show(name,fn())
    except Exception as e:show(name,{'error':type(e).__name__,'detail':str(e)[:220] if isinstance(e,RuntimeError) else 'read failed'})
def read_command(*args):
    p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=25)
    if p.returncode:raise RuntimeError('READ_FAILED '+Path(args[0]).name)
    return p.stdout

def main():
    assert os.geteuid()==0 and sys.flags.isolated and socket.gethostname().split('.')[0]=='yaygbkjqsl'
    os.environ.clear();os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',LC_ALL='C')
    raw=(BASE/'wo-cms-license-egress.json').read_bytes();s=json.loads(raw)
    assert s['phase']=='rolled_back' and s['new_id'] and s['helper_sha']==EXPECTED_HELPER
    point=Path(s['checkpoint']);assert point.resolve()==point and point.parent==BASE
    helper=point/'maintenance.py';assert hashlib.sha256(helper.read_bytes()).hexdigest()==EXPECTED_HELPER
    m=type('Reader',(object,),runpy.run_path(str(helper),run_name='cms_evidence_read_only'))
    old=m.inspect('wo-cms');candidate=m.inspect(s['new_id'])
    assert old['Id']==s['old']['Id'] and old['State']['Running'] and not candidate['State']['Running']
    show('RECEIPT',{'phase':s['phase'],'checkpoint':s['checkpoint'],'receipt_sha256':hashlib.sha256(raw).hexdigest(),'old_id':old['Id'],'candidate_id':candidate['Id'],'candidate_name':candidate['Name'],'candidate_started_at':candidate['State']['StartedAt'],'snapshot':s['snapshot_image'],'fresh_snapshot':s.get('fresh_snapshot_image'),'previous_operation':s.get('previous_operation'),'recorded_docker_version':s.get('docker_version')})
    version=json.loads(m.docker('version','--format','{{json .}}'))
    show('DOCKER_VERSION',{part:{k:v for k,v in version.get(part,{}).items() if k in ('Version','ApiVersion','MinAPIVersion','Os','Arch','KernelVersion','GitCommit')} for part in ('Client','Server')})
    info=json.loads(m.docker('info','--format','{{json .}}'))
    show('DOCKER_EFFECTIVE',{k:info.get(k) for k in ('ServerVersion','Driver','DockerRootDir','CgroupDriver','CgroupVersion','KernelVersion','SecurityOptions','MemoryLimit','SwapLimit','OomKillDisable','LiveRestoreEnabled','IPv4Forwarding')})
    show('ORIGINAL_RESTORED',{'full_profile_matches':m.profile(old)==m.profile(s['old']),'graph_driver':old.get('GraphDriver'),'recorded_capability_status':s.get('caps_status'),'docker_daemon_unchanged':m.daemon_identity()==s['docker_runtime']})
    expected=m.payload(s['old'],s['wan_mac'],s['tag'],s['snapshot_image'])
    safe={'Binds','Dns','RestartPolicy','OomKillDisable','CapAdd','CapDrop','SecurityOpt','UsernsMode','NetworkMode','Privileged','ReadonlyRootfs','Memory','MemorySwap','OomScoreAdj','CgroupnsMode','Runtime','IpcMode','PidMode'}
    delta={}
    for k in sorted(set(expected['HostConfig'])|set(candidate['HostConfig'])):
        a=expected['HostConfig'].get(k);b=candidate['HostConfig'].get(k)
        if a!=b:delta[k]={'expected':a,'actual':b} if k in safe else {'expected_sha256':digest(a),'actual_sha256':digest(b)}
    show('ALL_HOSTCONFIG_DIFFERENCES',delta)
    expected_config={k:v for k,v in expected.items() if k not in ('HostConfig','NetworkingConfig')}
    show('ALL_CONFIG_DIFFERENCES',{k:{'expected_sha256':digest(expected_config.get(k)),'actual_sha256':digest(candidate['Config'].get(k))} for k in sorted(set(expected_config)|set(candidate['Config'])) if expected_config.get(k)!=candidate['Config'].get(k)})
    show('CMS_ENV_AND_USER',{'user':candidate['Config']['User'],'env':{k:v for k,v in (x.split('=',1) for x in candidate['Config']['Env']) if k in ('PUBLIC_URL','TELEMETRY')},'transaction_label_matches':candidate['Config'].get('Labels',{}).get('com.aeroventa.cms-license')==s['tag']})
    show('MOUNTS',{'equal':m.mount_list(old)==m.mount_list(candidate),'original':m.mount_list(old),'candidate':m.mount_list(candidate)})
    def image_evidence():
        source=m.image_info(old['Image']);snap=m.image_info(s['snapshot_image'])
        return {'candidate_uses_selected_snapshot':candidate['Image']==snap['Id'],'snapshot_rootfs':snap['RootFS'],'matches_receipt_layers':snap['RootFS']['Layers']==s['snapshot_layers'],'original_layer_prefix':snap['RootFS']['Layers'][:len(source['RootFS']['Layers'])]==source['RootFS']['Layers'],'candidate_graph_driver':candidate.get('GraphDriver')}
    attempt('EXISTING_IMAGE',image_evidence)
    def file_evidence():
        live=m.layer_inventory(old);m.verify_layer_files(s)
        return {'stored_files_match_stopped_candidate':True,'current_layer_matches_recorded_inventory':sorted(live['paths'])==sorted(s['layer_inventory']['paths']) and sorted(live['files'],key=lambda x:x['path'])==sorted(s['layer_inventory']['files'],key=lambda x:x['path']),'current_inventory':live}
    attempt('EXISTING_LAYER_FILES',file_evidence)
    def stat_evidence():
        # HEAD reads metadata only; never archives/scans page media.
        result=[];api=s['docker_version']['ApiVersion']
        for path in s['layer_inventory']['paths']:
            row={'path':path}
            for name,cid in [('original',old['Id']),('candidate',candidate['Id'])]:
                h=m.Engine('localhost')
                try:
                    h.request('HEAD','/v'+api+'/containers/'+cid+'/archive?path='+quote(path,safe=''))
                    r=h.getresponse();r.read();assert r.status==200
                    row[name]=json.loads(base64.b64decode(r.getheader('X-Docker-Container-Path-Stat')))
                finally:h.close()
            result.append(row)
        return result
    attempt('CHANGED_PATH_METADATA',stat_evidence)
    show('CANDIDATE_ENDPOINTS',{name:{k:ep.get(k) for k in ('Aliases','GwPriority','IPAMConfig','IPAddress','Gateway','MacAddress','NetworkID','EndpointID')} for name,ep in candidate['NetworkSettings']['Networks'].items()})
    wan=json.loads(m.docker('network','inspect',m.WAN))[0]
    show('CURRENT_WAN',{'name':wan['Name'],'internal':wan['Internal'],'ipam':wan['IPAM'],'options':wan['Options'],'members':{v['Name']:cid for cid,v in wan.get('Containers',{}).items()}})
    show('ROLLBACK_FILES',{str(p):p.exists() for p in (m.BOOT,m.SVC,m.TIMER,m.HELPER)})
    attempt('CURRENT_CMS_FIREWALL',lambda:json.loads(read_command('/usr/sbin/nft','-j','list','table','inet','wo_web_out')))
    def socket_evidence():
        exe=next(p for p in ('/usr/bin/ss','/usr/sbin/ss') if Path(p).exists())
        rows=[x for x in read_command(exe,'-xlpnH').decode().splitlines() if '/run/wo-directus.sock' in x]
        socket_units=[x for x in read_command('/usr/bin/systemctl','list-sockets','--all','--no-legend','--no-pager').decode().splitlines() if '/run/wo-directus.sock' in x]
        output=[];all_units=set(re.findall(r'([A-Za-z0-9@_.-]+\.(?:socket|service))', '\n'.join(socket_units)))
        for pid in sorted(set(re.findall(r'pid=(\d+)', '\n'.join(rows)))):
            root=Path('/proc')/pid;args=[x.decode(errors='replace') for x in (root/'cmdline').read_bytes().split(b'\0') if x]
            sensitive=bool(re.search(r'(?i)password|token|secret|authorization|license|private.key|api[_-]?key|bearer|credential',' '.join(args)))
            row={'pid':pid,'args':args if not sensitive else ['sensitive arguments omitted'],'netns':os.readlink(root/'ns/net'),'original_netns':os.readlink('/proc/'+str(old['State']['Pid'])+'/ns/net'),'host_netns':os.readlink('/proc/1/ns/net')}
            groups=(root/'cgroup').read_text();units=re.findall(r'/([^/\n]+\.service)(?:/|$)',groups)
            row['units']=units;row['backend_source']=[];all_units.update(units)
            for arg in args:
                p=Path(arg)
                if not p.is_absolute() or not p.is_file() or p.stat().st_size>262144:continue
                data=p.read_bytes()
                if data.startswith(b'\x7fELF'):continue
                lines=[]
                for n,line in enumerate(data.decode(errors='replace').splitlines(),1):
                    if not re.search(r'wo-directus|wo-cms|8055',line):continue
                    if re.search(r'(?i)password|token|secret|authorization|license|private.key|api[_-]?key|bearer|credential',line):line='[sensitive line omitted]'
                    lines.append({'line':n,'text':line[:1400]})
                if lines:row['backend_source'].append({'path':arg,'sha256':hashlib.sha256(data).hexdigest(),'cms_lines':lines})
            for unit in units:
                text=read_command('/usr/bin/systemctl','show',unit,'-p','FragmentPath','-p','NetworkNamespacePath','-p','JoinsNamespaceOf','-p','Requires','-p','After').decode()
                row['unit_properties']=text
            output.append(row)
        unit_details=[]
        for unit in sorted(all_units):
            props=read_command('/usr/bin/systemctl','show',unit,'-p','FragmentPath','-p','ExecStart','-p','NetworkNamespacePath','-p','JoinsNamespaceOf','-p','Requires','-p','After').decode()
            lines=[line if not re.search(r'(?i)password|token|secret|authorization|license|private.key|api[_-]?key|bearer|credential',line) else '[sensitive property omitted]' for line in props.splitlines()]
            detail={'unit':unit,'properties':lines,'cms_source':[]}
            paths=set(re.findall(r'(?:/usr/local/sbin|/root|/opt)/[A-Za-z0-9_./-]+',props))
            for value in sorted(paths):
                p=Path(value)
                if not p.is_file() or p.stat().st_size>262144:continue
                data=p.read_bytes()
                if data.startswith(b'\x7fELF'):continue
                cms=[]
                for n,line in enumerate(data.decode(errors='replace').splitlines(),1):
                    if re.search(r'wo-directus|wo-cms|8055',line):
                        if re.search(r'(?i)password|token|secret|authorization|license|private.key|api[_-]?key|bearer|credential',line):line='[sensitive line omitted]'
                        cms.append({'line':n,'text':line[:1400]})
                if cms:detail['cms_source'].append({'path':value,'sha256':hashlib.sha256(data).hexdigest(),'cms_lines':cms})
            unit_details.append(detail)
        return {'socket_listeners':rows,'socket_units':socket_units,'unit_details':unit_details,'processes':output}
    attempt('PRIVATE_CMS_SOCKET_ROUTE',socket_evidence)
    show('READ_ONLY_COMPLETE',{'containers_created':0,'images_created':0,'processes_started_in_candidate':0,'configuration_writes':0,'license_calls':0,'sensitive_environment_values_filtered':True})
if __name__=='__main__':
    try:main()
    except Exception as e:print('READ_STOP '+type(e).__name__,file=sys.stderr);sys.exit(1)
