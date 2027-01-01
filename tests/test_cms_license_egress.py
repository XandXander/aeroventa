"""Offline root-operation regression checks; never contacts a VPS or a license service."""
import copy, importlib.util, io, json, os, shutil, stat, subprocess, sys, tarfile, tempfile
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
P=Path(__file__).resolve().parents[1]/'scripts/admin/pr12-cms-license-egress.py'
spec=importlib.util.spec_from_file_location('cms_egress',P);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
native="def web():\n expected=set()\n need(set(wan['Containers'])==expected,'WAN_SCOPE')\n return expected\n"
after=m.native_patch(native)
assert after.count("need(set(wan['Containers'])==expected,'WAN_SCOPE')")==1
try:m.native_patch(after);raise AssertionError('Duplicate guard accepted')
except RuntimeError:pass
old='''add table inet wo_web_out
flush table inet wo_web_out
table inet wo_web_out {
 chain input { type filter hook input priority -15; policy accept; iifname "wo-web0" counter drop; }
 chain forward {
  type filter hook forward priority -15; policy accept;
  iifname "wo-web0" oifname "wo-web0" return
  oifname "wo-web0" ct state established,related return
  oifname "wo-web0" drop
  iifname "wo-web0" oifname "eth0" meta nfproto ipv4 tcp dport {80,443} accept
  iifname "wo-web0" drop
 }
}
'''
peers_wan={'wo-consult':{'ip':'172.19.0.11','mac':'02:42:ac:13:00:11'},'wo-main-eis':{'ip':'172.19.0.12','mac':'02:42:ac:13:00:12'},'wo-n8n-worker':{'ip':'172.19.0.13','mac':'02:42:ac:13:00:13'},'wo-traefik-int':{'ip':'172.19.0.14','mac':'02:42:ac:13:00:14'}}
fw=m.firewall(old,'02:ae:01:02:03:04')
start=m.start_guard('02:ae:01:02:03:04',peers_wan)
assert fw.index('av-cms-egress-deny')<fw.index('oifname "wo-web0" return')
assert 'timeout 5m' in fw and 'meta ibrname "wo-web0" ether saddr' in fw
assert 'av-cms-unknown-mac' not in fw and '02:42:ac:13:00:11' not in fw and '172.19.0.14' not in fw
assert 'av-cms-unknown-mac' in start and 'av-cms-unknown-ip' in start and 'av-cms-unknown-l2' in start
assert '02:42:ac:13:00:11' in start and '172.19.0.14' in start
try:m.firewall(fw,'02:ae:01:02:03:04');raise AssertionError('Duplicate firewall accepted')
except RuntimeError:pass
try:m.start_guard('02:ae:01:02:03:04',{});raise AssertionError('Missing peer identities accepted')
except RuntimeError:pass
Path('/tmp/av-cms-egress-ci.nft').write_text(fw)
Path('/tmp/av-cms-egress-start-ci.nft').write_text(start)
# Owner's actual nine capabilities and generated layer must survive replacement.
owner_caps=['CAP_'+c for c in ('CHOWN','DAC_OVERRIDE','FOWNER','FSETID','KILL','NET_BIND_SERVICE','SETGID','SETPCAP','SETUID')]
fixture={'Id':'a'*64,'Image':'sha256:original','Config':{'Env':['PUBLIC_URL=http://wo-cms:8055','TELEMETRY=false','EXISTING=private-fixture'],'User':'node','Labels':{}},'HostConfig':{'CapAdd':owner_caps,'CapDrop':['ALL'],'SecurityOpt':['no-new-privileges:true'],'Dns':['127.0.0.1'],'Binds':['wo-cms-vol:/directus/uploads:rw,z'],'NetworkMode':m.NET,'RestartPolicy':{'Name':'unless-stopped'}},'Mounts':[{'Type':'volume','Name':'wo-cms-vol','Destination':'/directus/uploads','Source':'/existing-volume','RW':True,'Mode':'z','Propagation':''}],'NetworkSettings':{'Networks':{m.NET:{'Aliases':['wo-cms','a'*12],'IPAMConfig':None}}}}
saved=copy.deepcopy(fixture)
c=m.payload(fixture,'02:ae:01:02:03:04','fixture','sha256:preserved')
m.validate_payload(fixture,c)
assert fixture==saved and c['Image']=='sha256:preserved'
assert c['HostConfig']['CapAdd']==owner_caps and c['HostConfig']['CapDrop']==['ALL']
assert c['HostConfig']['SecurityOpt']==fixture['HostConfig']['SecurityOpt']
assert c['HostConfig']['Binds']==fixture['HostConfig']['Binds']
bad=copy.deepcopy(c);bad['HostConfig']['CapAdd'].append('CAP_NET_RAW')
try:m.validate_payload(fixture,bad);raise AssertionError('Capability expansion accepted')
except RuntimeError:pass
content=b'generated extension and retained settings'
f={'path':'/directus/node_modules/.directus/app-extensions/_virtual_entry.js','sha':m.sha(content),'size':len(content),'mode':0o644,'uid':1000,'gid':1000}
def archive_bytes(data):
    stream=io.BytesIO()
    with tarfile.open(fileobj=stream,mode='w') as a:
        t=tarfile.TarInfo('_virtual_entry.js');t.size=len(data);t.mode=f['mode'];t.uid=f['uid'];t.gid=f['gid'];a.addfile(t,io.BytesIO(data))
    return stream.getvalue()
layer_state={'old':{'Id':'original'},'id_maps':{'uid':[[0,0,4294967295]],'gid':[[0,0,4294967295]]},'new_id':'staged','layer_inventory':{'pids_empty':True,'files':[f]}}
with patch.object(m,'docker',return_value=archive_bytes(content)):m.verify_layer_files(layer_state)
with patch.object(m,'docker',return_value=archive_bytes(b'X'*len(content))):
    try:m.verify_layer_files(layer_state);raise AssertionError('Changed layer accepted')
    except RuntimeError as e:assert str(e)=='SNAPSHOT_LAYER_BYTES_OR_EFFECTIVE_OWNER_DRIFT'
# Exactly the observed null->false normalization is permitted, not true/false drift.
legacy=copy.deepcopy(fixture);legacy['HostConfig']['OomKillDisable']=None
normalized=copy.deepcopy(c);normalized['HostConfig']['OomKillDisable']=False
m.validate_payload(legacy,normalized)
normalized['HostConfig']['OomKillDisable']=True
try:m.validate_payload(legacy,normalized);raise AssertionError('OOM behavior changed')
except RuntimeError:pass
for invalid in (0,1,'false'):
    try:m.effective_oom(invalid);raise AssertionError('Non-boolean OOM option accepted')
    except RuntimeError:pass
mapped={'old':{'Id':'original'},'new_id':'staged','id_maps':{'uid':[[0,100000,65536]],'gid':[[0,100000,65536]]},'layer_inventory':{'pids_empty':True,'files':[f]}}
meta={'uid':101000,'gid':101000,'mode':0o644,'mtime':0,'size':len(content),'sha':m.sha(content),'kind':'file','pax':{}}
with patch.object(m,'archive_entry',return_value=meta):m.verify_layer_files(mapped)
def changed_owner(cid,path,kind):
    d=dict(meta)
    if cid=='staged':d['uid']=101001
    return d
with patch.object(m,'archive_entry',side_effect=changed_owner):
    try:m.verify_layer_files(mapped);raise AssertionError('Real ownership change accepted')
    except RuntimeError:pass
assert m.mapped_id(1000,[[0,100000,65536]])==101000
print('USERNS_AND_OOM_PASS exact observed default only; host/container UID spaces verified; ownership drift refused')
# Retained candidate preflight must reuse only the exact stopped artifact.
prior_tag='20261231T135919Z';real_old=copy.deepcopy(fixture);real_old['HostConfig']['OomKillDisable']=None
pc=m.payload(real_old,'02:ae:01:02:03:04',prior_tag,'sha256:preserved')
retained={'Id':'staged','Image':'sha256:preserved','Name':'/wo-cms-stage-'+prior_tag,'State':{'Running':False,'StartedAt':'0001-01-01T00:00:00Z'},'Config':{k:v for k,v in pc.items() if k not in ('HostConfig','NetworkingConfig')},'HostConfig':copy.deepcopy(pc['HostConfig']),'Mounts':copy.deepcopy(real_old['Mounts']),'NetworkSettings':{'Networks':{m.NET:{},m.WAN:{'GwPriority':1,'IPAMConfig':{'IPv4Address':m.IP},'MacAddress':'02:ae:01:02:03:04'}}}}
retained['HostConfig'].update(OomKillDisable=False,RestartPolicy={'Name':'no','MaximumRetryCount':0})
previous={'data':{'new_id':'staged','tag':prior_tag,'snapshot_image':'sha256:preserved','snapshot_layers':['base','kept']}}
def existing_image(image):return {'Id':image,'RootFS':{'Layers':['base'] if image==real_old['Image'] else ['base','kept']}}
with patch.object(m,'inspect',return_value=retained),patch.object(m,'image_info',side_effect=existing_image),patch.object(m,'read_id_maps',return_value={'uid':[[0,100000,65536]],'gid':[[0,100000,65536]]}),patch.object(m,'verify_layer_files'):
    reused,im,maps=m.retained_candidate(previous,real_old,{},'02:ae:01:02:03:04')
    assert reused['Id']=='staged'
    retained['State']['StartedAt']='2026-12-31T01:00:00Z'
    try:m.retained_candidate(previous,real_old,{},'02:ae:01:02:03:04');raise AssertionError('Previously started artifact reused')
    except RuntimeError:pass
calls=[]
def socket_read(*args,**kw):
    calls.append(args);return b'active' if 'is-active' in args else b''
with patch.object(m,'checked'),patch.object(m,'run',side_effect=socket_read),patch.object(Path,'lstat',return_value=SimpleNamespace(st_mode=stat.S_IFSOCK|0o600,st_uid=0)):m.reset_cms_proxy({'socket_helper_sha':m.SOCKET_HELPER_SHA})
assert calls==[('/usr/bin/systemctl','stop','wo-directus.service'),('/usr/bin/systemctl','reset-failed','wo-directus.service','wo-directus.socket'),('/usr/bin/systemctl','start','wo-directus.socket')]
# Guard entrypoint contains no create or commit call; legacy helpers are unreachable.
import ast
module=ast.parse(P.read_text());apply=next(n for n in module.body if isinstance(n,ast.FunctionDef) and n.name=='apply')
assert not any(isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in ('create','snapshot_current') for n in ast.walk(apply))
print('RETAINED_AND_PROXY_PASS no create/commit in resume; only exact never-started candidate reused; only CMS proxy service rebound')
# Validate systemd's actual ordering-graph checker, without installing/starting units.
assert shutil.which('systemd-analyze'), 'systemd-analyze required for source proof'
rows=[{'unit':'docker.service','dropin':False,'name':'docker.service','text':'[Unit]\nDescription=fixture docker\n[Service]\nType=oneshot\nExecStart=/usr/bin/true\n'}, {'unit':'wo-recovery-network.service','dropin':False,'name':'wo-recovery-network.service','text':'[Unit]\nDescription=fixture firewall\nBefore=docker.service\n[Service]\nType=oneshot\nRemainAfterExit=yes\nExecStart=/usr/bin/true\n'}]
m.validate_units(rows)
cycle=copy.deepcopy(rows);cycle[1]['text']=cycle[1]['text'].replace('Before=docker.service','Before=docker.service\nAfter=docker.service')
try:m.validate_units(cycle);raise AssertionError('Systemd cycle accepted')
except RuntimeError:pass
print('SYSTEMD_GRAPH_PASS acyclic dependency accepted; deliberate cycle rejected; no service started')
# Replay EXACT owner-provided stdout. A warning is not part of an image ID.
reported='sha256:e18c5f99532a27c56e51d7e22d4861079cfb039e511ad5973da69b8ff9ee4b1f'
reported_stdout='Flag --pause has been deprecated, and enabled by default. Use --no-pause to disable pausing during commit.\n'+reported+'\n'
assert m.extracted_image_id(reported_stdout)==reported
for invalid in ('',reported+'\nsha256:'+'f'*64, 'prefix '+reported):
    try:m.extracted_image_id(invalid);raise AssertionError('Ambiguous or malformed image ID accepted')
    except RuntimeError:pass
base_id='sha256:'+'1'*64;fresh_id='sha256:'+'2'*64
base_image={'Id':base_id,'RootFS':{'Type':'layers','Layers':['base']},'Config':{'User':'node'}}
fresh_image={'Id':fresh_id,'RootFS':{'Type':'layers','Layers':['base','actual-full-diff']},'Config':{'User':'node'}}
previous_image=copy.deepcopy(fresh_image);previous_image['Id']=reported
for scenario in ('matching','missing','different-layer'):
    prior=copy.deepcopy(previous_image)
    if scenario=='missing':prior=None
    if scenario=='different-layer':prior['RootFS']['Layers'][-1]='old-full-diff'
    def fake_image(image,optional=False):return {base_id:base_image,fresh_id:fresh_image,reported:prior}[image]
    op={'old':{'Id':'actual','Image':base_id}}
    with patch.object(m,'record'),patch.object(m,'docker',return_value=(fresh_id+'\n').encode()) as dc,patch.object(m,'image_info',side_effect=fake_image):
        m.snapshot_current(op,{'snapshot_image':reported_stdout})
        assert dc.call_args.args[0]=='commit' and not any('--pause' in a for a in dc.call_args.args)
        assert op['snapshot_reused']==(scenario=='matching')
        assert op['snapshot_image']==(reported if scenario=='matching' else fresh_id)
        assert op['fresh_snapshot_image']==fresh_id
# Preserve the old receipt byte-for-byte; never unlink global state to continue.
with tempfile.TemporaryDirectory() as td:
    base=Path(td);point=base/'previous';point.mkdir(mode=0o700)
    for name,data in [('maintenance.py',b'previous helper'),('main.before',b'm'),('native.before',b'n'),('firewall.before',b'f')]:
        (point/name).write_bytes(data)
    receipt={'format':'AEROVENTA_CMS_EGRESS_V2','phase':'rolled_back','checkpoint':str(point),'helper_sha':m.sha(b'previous helper'),'snapshot_image':reported_stdout}
    state=base/'current.json';raw=(json.dumps(receipt)+'\n').encode();state.write_bytes(raw)
    def check_local(path,digest=None):
        b=path.read_bytes();m.need(digest is None or m.sha(b)==digest,'SHA');return b
    original_lstat=Path.lstat
    def owned_lstat(path):
        st=original_lstat(path)
        if path==point:
            values=list(st);values[4]=0;return os.stat_result(values)
        return st
    with patch.object(Path,'lstat',owned_lstat),patch.multiple(m,BASE=base,STATE=state,MAIN_SHA=m.sha(b'm'),NATIVE_SHA=m.sha(b'n'),FW_SHA=m.sha(b'f')),patch.object(m,'checked',side_effect=check_local):
        previous=m.previous_operation(True);history=m.preserve_receipt(previous)
        assert state.read_bytes()==raw and Path(history['path']).read_bytes()==raw
        state.write_text(json.dumps({'phase':'preparing','previous_operation':history}))
        assert Path(history['path']).read_bytes()==raw
        try:m.previous_operation(True);raise AssertionError('Active transaction resumed')
        except RuntimeError:pass
assert m.restart_argument({'Name':'on-failure','MaximumRetryCount':3})=='on-failure:3'
print('RESUME_AND_COMMIT_PASS exact real stdout parsed; missing/stale snapshots not reused; full diff matched; history immutable; active transaction refused')
# Exact retrieved proxy: original and approved successor, fail-closed exceptions.
actual_proxy=P.parents[2]/'docs/recovery/BUILD4_DIRECTUS_PROXY_ACTUAL_20261231.txt'
before=actual_proxy.read_bytes();assert m.sha(before)==m.SOCKET_HELPER_SHA
patched=m.build_proxy(before);assert b"trusted('/root/" not in patched
proxy_ast=ast.parse(patched);functions=ast.Module(body=[x for x in proxy_ast.body if isinstance(x,ast.FunctionDef)],type_ignores=[])
import hashlib
ns={'hashlib':hashlib,'json':json,'os':SimpleNamespace(stat=lambda p:SimpleNamespace(st_mode=0o600))}
exec(compile(functions,'proxy-guard-test','exec'),ns)
cms=copy.deepcopy(retained);cms['State'].update(Running=True,Pid=123);cms['HostConfig'].update(Privileged=False,PortBindings={})
cms['Config']['Labels']['com.work-online.recovery']='1';cms['Config']['Env'].append('DB_DATABASE=av_dec16')
cms['NetworkSettings']['Networks'][m.WAN].update(IPAddress=m.IP)
recipe={'format':'AEROVENTA_CMS_EGRESS_V6','phase':'handover','new_id':cms['Id'],'snapshot_image':cms['Image'],'proxy_candidate_profile':ns['fingerprint'](cms),'socket_helper_sha':m.sha(patched),'fw_after_sha':m.sha(b'policy'),'wan_ip':m.IP,'wan_mac':'02:ae:01:02:03:04'}
def trusted_fixture(path):
    if path.endswith('wo-cms-license-egress.json'):return json.dumps(recipe).encode()
    if path.endswith('wo-directus'):return patched
    if path.endswith('web-out.nft'):return b'policy'
    raise AssertionError('Unexpected protected read '+path)
def proxy_command(args,**kw):
    if args[0]=='/usr/bin/docker':return json.dumps([cms]).encode()
    marker='av-cms-egress-deny' if 'inet' in args else 'av-cms-lateral-deny'
    return json.dumps({'nftables':[{'rule':{'comment':marker}}]}).encode()
ns['trusted']=trusted_fixture;ns['subprocess']=SimpleNamespace(check_output=proxy_command)
assert ns['approved_successor'](cms) and ns['app']()==(cms['Id'],123)
recipe['phase']='failed'
try:ns['approved_successor'](cms);raise AssertionError('Unapproved phase accepted')
except AssertionError as e:
    if str(e)=='Unapproved phase accepted':raise
recipe['phase']='handover';recipe['new_id']='another'
try:ns['approved_successor'](cms);raise AssertionError('Another identity accepted')
except AssertionError as e:
    if str(e)=='Another identity accepted':raise
recipe['new_id']=cms['Id'];cms['NetworkSettings']['Networks']['third-network']={}
try:ns['approved_successor'](cms);raise AssertionError('Extra network accepted')
except AssertionError as e:
    if str(e)=='Extra network accepted':raise
cms['NetworkSettings']['Networks'].pop('third-network')
# Both real command errors survive rollback failure; stderr content never escapes.
original=m.OperationFailure('private-readback','systemctl','start',1,b'private-token=hidden')
second=m.OperationFailure('rollback-private','systemctl','start',3,b'other-hidden')
op={'checkpoint':'fixture-point'}
with patch.object(m,'record'),patch.object(m,'rollback',side_effect=second):m.finish_failure(op,original)
assert op['original_error']['returncode']==1 and op['rollback_error']['returncode']==3
assert 'private-token' not in json.dumps(op) and 'other-hidden' not in json.dumps(op)
assert op['original_error']['stage']=='private-readback'
print('V5_PROXY_AND_FAILURE_PASS exact protected successor; third network/identity/unapproved phase refused; original and rollback failure retained; no secrets')
# Rollback an accepted operation and refuse to overwrite third-party drift.
with tempfile.TemporaryDirectory() as td:
    d=Path(td);point=d/'point';point.mkdir();m.BASE=d
    m.MAIN=d/'main';m.MAIN.write_bytes(b'main');m.MAIN_SHA=m.sha(b'main')
    m.FW=d/'firewall';m.NATIVE=d/'native';m.STATE=d/'state'
    m.SVC=d/'service';m.TIMER=d/'timer';m.BOOT=d/'boot-dropin';m.HELPER=d/'helper'
    m.BOOT.write_bytes(m.BOOT_TEXT)
    m.SOCKET_HELPER=d/'proxy';m.SOCKET_HELPER.write_bytes(b'proxy');m.SOCKET_HELPER_SHA=m.sha(b'proxy')
    m.SVC.write_bytes(m.SERVICE);m.TIMER.write_bytes(m.TIMING)
    (point/'firewall.before').write_bytes(b'old firewall');(point/'native.before').write_bytes(b'old native')
    m.FW.write_bytes(b'new firewall');m.NATIVE.write_bytes(b'new native')
    old_id='a'*64;new_id='b'*64
    old_c=copy.deepcopy(fixture);old_c.update(Id=old_id,Image='same-image',Name='/wo-cms-before',State={'Running':False,'Paused':False})
    new_c={'Id':new_id,'Image':'preserved-image','Name':'/wo-cms','State':{'Running':True,'Paused':False},'HostConfig':{'RestartPolicy':{'Name':'unless-stopped','MaximumRetryCount':0}}}
    cs={old_id:old_c,new_id:new_c};calls=[]
    def fake_inspect(key):return cs[key]
    def fake_docker(*a,**kw):
        calls.append(a)
        if a[0]=='stop':cs[a[-1]]['State']['Running']=False
        elif a[0]=='start':cs[a[1]]['State']['Running']=True
        elif a[0]=='rename':cs[a[1]]['Name']='/'+a[2]
        elif a[0]=='update' and '--restart=no' in a:cs[a[-1]]['HostConfig']['RestartPolicy']={'Name':'no','MaximumRetryCount':0}
        return b''
    def check_file(path,digest=None):
        b=path.read_bytes();m.need(digest is None or m.sha(b)==digest,'SHA');return b
    s={'snapshot_image':'preserved-image','phase':'accepted','checkpoint':str(point),'tag':'fixture','new_id':new_id,'old':old_c,'peers':{'unchanged':True},'fw_after_sha':m.sha(b'new firewall'),'native_after_sha':m.sha(b'new native'),'modes':{str(m.FW):0o600,str(m.NATIVE):0o600}}
    with patch.object(m,'checked',side_effect=check_file),patch.object(m,'inspect',side_effect=fake_inspect),patch.object(m,'docker',side_effect=fake_docker),patch.object(m,'run',return_value=b''),patch.object(m,'private_ping'),patch.object(m,'wait_ping'),patch.object(m,'backend_ping'),patch.object(m,'reset_cms_proxy'),patch.object(m,'prove_proxy_namespace'),patch.object(m,'peers',return_value=s['peers']),patch.object(m.subprocess,'run') as process:
        process.return_value.returncode=1
        m.FW.write_bytes(b'external update')
        try:m.rollback(s);raise AssertionError('External drift overwritten')
        except RuntimeError:pass
        assert not calls and m.FW.read_bytes()==b'external update'
        m.FW.write_bytes(b'new firewall');m.rollback(s)
        assert any(x[0]=='stop' for x in calls) and not new_c['State']['Running'] and new_c['HostConfig']['RestartPolicy']['Name']=='no'
        assert m.FW.read_bytes()==b'old firewall' and m.NATIVE.read_bytes()==b'old native'
        assert old_c['Name']=='/wo-cms' and old_c['State']['Running'] and not new_c['State']['Running']
        assert json.loads(m.STATE.read_text())['phase']=='rolled_back'
        assert any(x.read_bytes()==m.STATE.read_bytes() for x in point.glob('receipt.rolled_back.*.json'))
        assert not m.SVC.exists() and not m.TIMER.exists() and not m.BOOT.exists()
print('CMS_EGRESS_SOURCE_PASS exact capabilities, preserved writable files, systemd cycle refusal, snapshot rollback, scoped guard, early L3 deny, all-ethernet L2 isolation, expiring destinations, exact rollback and drift refusal; Docker/root mocked, NOT production acceptance')
# V6: actual preflight_current entry, configured vs runtime endpoint, phase-aware resume.
mac='02:ae:01:02:03:04'
stopped={'Id':'c'*64,'Name':'/wo-cms-reverted-'+prior_tag,'Image':'sha256:preserved','State':{'Running':False,'Paused':False},'Config':retained['Config'],'HostConfig':copy.deepcopy(retained['HostConfig']),'Mounts':copy.deepcopy(real_old['Mounts']),'NetworkSettings':{'Networks':{m.NET:{},m.WAN:{'GwPriority':1,'IPAMConfig':{'IPv4Address':m.IP},'MacAddress':''}}}}
original_live=copy.deepcopy(real_old);original_live.update(Id='095c3f4bc4dc'+'0'*52,Name='/wo-cms',State={'Running':True,'Paused':False,'Pid':42})
receipt={'format':'AEROVENTA_CMS_EGRESS_V4','phase':'failed','tag':prior_tag,'old':original_live,'new_id':stopped['Id'],'snapshot_image':'sha256:preserved','snapshot_layers':['base','kept'],'wan_mac':mac,'peers':{'unchanged':True},'checkpoint':'/srv/recovery/evidence/fixture'}
persisted={'DesiredMacAddress':mac,'IPAMConfig_IPv4Address':m.IP,'GwPriority':1,'MacAddress':'','IPAddress':''}
def inspect_current(name):
    return original_live if name in (original_live['Id'],'wo-cms') else stopped
with patch.object(m,'inspect',side_effect=inspect_current),patch.object(m,'image_info',side_effect=existing_image),patch.object(m,'same_effective_profile',return_value=True),patch.object(m,'validate_payload'),patch.object(m,'payload',return_value=pc),patch.object(m,'docker',return_value=b''),patch.object(m,'mount_list',return_value=[]),patch.object(m,'peers',return_value=receipt['peers']),patch.object(m,'checked',return_value=b'baseline'),patch.object(m,'engine_version',return_value={'Version':'29.1.3'}),patch.object(m,'persisted_endpoint',return_value=persisted),patch.object(m,'FW',Path('/tmp/fw')),patch.object(m,'NATIVE',Path('/tmp/native')):
    old,cand,image=m.preflight_current(receipt)
    assert cand['Id']==stopped['Id']
    stopped['NetworkSettings']['Networks'][m.WAN]['MacAddress']=''
    m.preflight_current(dict(receipt,phase='rolled_back'))
    persisted['DesiredMacAddress']='02:ae:00:00:00:00'
    try:m.preflight_current(receipt);raise AssertionError('Desired MAC drift accepted')
    except RuntimeError as e:assert str(e).startswith('CURRENT_ENDPOINT') and 'desired_mac' in str(e)
    persisted['DesiredMacAddress']=mac;persisted['IPAMConfig_IPv4Address']='172.19.255.1'
    try:m.preflight_current(receipt);raise AssertionError('Persisted IPAM drift accepted')
    except RuntimeError as e:assert 'persisted_ipam' in str(e)
    persisted['IPAMConfig_IPv4Address']=m.IP
    stopped['NetworkSettings']['Networks'][m.WAN]['GwPriority']=0
    try:m.preflight_current(receipt);raise AssertionError('GwPriority drift accepted')
    except RuntimeError as e:assert 'inspect_gwpriority' in str(e)
    stopped['NetworkSettings']['Networks'][m.WAN]['GwPriority']=1
    try:m.preflight_current(dict(receipt,phase='preparing'));raise AssertionError('Active phase resumed')
    except RuntimeError as e:assert str(e)=='RESUME_PHASE_REQUIRED'
m.runtime_wan_endpoint({'IPAddress':m.IP,'MacAddress':mac,'GwPriority':1},mac)
try:m.runtime_wan_endpoint({'IPAddress':m.IP,'MacAddress':'','GwPriority':1},mac);raise AssertionError('Empty runtime MAC accepted')
except RuntimeError as e:assert str(e).startswith('RUNTIME_ENDPOINT') and 'runtime_mac' in str(e)
apply_src=P.read_text().split('def apply(',1)[1].split('def finish_failure',1)[0]
assert apply_src.index('recover_original_access(')<apply_src.index('preflight_current(')
assert 'create(' not in apply_src and 'snapshot_current(' not in apply_src
layer_src=P.read_text().split('def runtime_layer',1)[1].split('def build_proxy',1)[0]
assert layer_src.index("docker('pause'")<layer_src.index("docker('diff'")
print('V6_PREFLIGHT_AND_RECOVERY_PASS stopped operational MAC ignored; desired/IPAM/GwPriority drift refused; failed and rolled_back resume; original recovery precedes candidate preflight; pause before diff')
# Start window drops unknown identity; permanent policy does not pin neighbor IP/MAC; timer uses typed D-Bus uint64.
apply_src=P.read_text().split('def apply(',1)[1].split('def finish_failure',1)[0]
assert apply_src.index('prove_start_policy(')<apply_src.index("docker('start'")
assert apply_src.index("docker('start'")<apply_src.index('drop_start_guard()')
assert 'av-cms-unknown-mac' in start and 'av-cms-unknown-mac' not in fw
assert "run('/usr/bin/systemctl'" not in P.read_text().split('def timer_next_monotonic_usec',1)[1].split('def refresh_restricted',1)[0]
assert "busctl" in P.read_text().split('def timer_next_monotonic_usec',1)[1].split('def refresh_restricted',1)[0]
tail_src=P.read_text().split('def complete_owned_rollback_tail',1)[1].split('def recover_original_access',1)[0]
assert tail_src.index('verify_owned_operation_files(')<tail_src.index('prove_candidate_stopped(')<tail_src.index("nft','delete'")
rb_src=P.read_text().split('def rollback(',1)[1].split('def apply(',1)[0]
assert rb_src.index('verify_owned_operation_files(')<rb_src.index('prove_candidate_stopped(')<rb_src.index("nft','delete'")
now_mono=m.time.clock_gettime_ns(m.time.CLOCK_MONOTONIC)//1000
next_mono=now_mono+60_000_000
nft_ok={'nftables':[{'set':{'flags':['timeout'],'timeout':300,'elem':[{'elem':{'val':'1.1.1.1','timeout':300,'expires':240}}]}}]}
timer_path='o "/org/freedesktop/systemd1/unit/wo_2dcms_2dlicense_2drefresh_2etimer"\n'
timer_json=json.dumps({'type':'t','data':next_mono})
def refresh_run(*a,**kw):
    if a[:3]==('/usr/bin/systemctl','start','wo-cms-license-refresh.service'):return b''
    if a[1:3]==('show','wo-cms-license-refresh.service'):return b'success\n0\n'
    if a[0]=='/usr/bin/busctl' and 'GetUnit' in a:return timer_path.encode()
    if a[0]=='/usr/bin/busctl' and 'NextElapseUSecMonotonic' in a:return timer_json.encode()
    if a[1]=='show':return b'ActiveState=active\nSubState=waiting\nUnitFileState=enabled\n'
    if a[0]=='/usr/sbin/nft':return json.dumps(nft_ok).encode()
    raise AssertionError(a)
with patch.object(m,'run',side_effect=refresh_run):
    proof=m.refresh_restricted()
    assert proof['remain_usec']>0 and proof['next_fire_utc'] and proof['set_lifetimes'][0]['expires_sec']==240
def refresh_duration(*a,**kw):
    if a[0]=='/usr/bin/busctl' and 'NextElapseUSecMonotonic' in a:return b'15min 3.441099s'
    return refresh_run(*a,**kw)
with patch.object(m,'run',side_effect=refresh_duration):
    try:m.refresh_restricted();raise AssertionError('Timespan timer accepted')
    except (RuntimeError,json.JSONDecodeError,ValueError):pass
nft_ok['nftables'][0]['set']['elem']=[{'elem':{'val':'1.1.1.1'}}]
with patch.object(m,'run',side_effect=refresh_run):
    try:m.refresh_restricted();raise AssertionError('Set presence without expiry accepted')
    except RuntimeError as e:assert str(e)=='REFRESH_SET_EXPIRES'
assert shutil.which('busctl') and shutil.which('systemctl'), 'busctl/systemctl required for actual timer format proof'
live_unit=None;shown=''
for row in subprocess.check_output(['systemctl','list-timers','--all','--no-legend','--no-pager'],text=True).splitlines():
    parts=row.split()
    if not parts:continue
    unit=parts[-2] if parts[-1].endswith('.service') else parts[-1]
    if not unit.endswith('.timer'):continue
    value=subprocess.check_output(['systemctl','show',unit,'-p','NextElapseUSecMonotonic','--value'],text=True).strip()
    if value and not value.isdigit():
        live_unit=unit;shown=value;break
assert live_unit and shown and not shown.isdigit(), shown
got=subprocess.check_output(['busctl','call','org.freedesktop.systemd1','/org/freedesktop/systemd1','org.freedesktop.systemd1.Manager','GetUnit','s',live_unit],text=True).strip()
assert got.startswith('o "/org/freedesktop/systemd1/unit/') and got.endswith('"')
path=got.split('"')[1]
typed=json.loads(subprocess.check_output(['busctl','--json=short','get-property','org.freedesktop.systemd1',path,'org.freedesktop.systemd1.Timer','NextElapseUSecMonotonic'],text=True))
assert typed.get('type')=='t' and isinstance(typed.get('data'),int)
print('V6_FAILCLOSE_STOP_AND_LIFETIME_PASS start-window unknown drop; permanent policy leaves neighbor IP/MAC dynamic; typed busctl uint64; nft expires required')
