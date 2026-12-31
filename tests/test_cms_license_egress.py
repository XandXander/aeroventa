"""Offline root-operation regression checks; never contacts a VPS or a license service."""
import copy, importlib.util, io, json, shutil, subprocess, sys, tarfile, tempfile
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
fw=m.firewall(old,'02:ae:01:02:03:04')
assert fw.index('av-cms-egress-deny')<fw.index('oifname "wo-web0" return')
assert 'timeout 5m' in fw and 'meta ibrname "wo-web0" ether saddr' in fw
try:m.firewall(fw,'02:ae:01:02:03:04');raise AssertionError('Duplicate firewall accepted')
except RuntimeError:pass
Path('/tmp/av-cms-egress-ci.nft').write_text(fw)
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
layer_state={'new_id':'staged','layer_inventory':{'pids_empty':True,'files':[f]}}
with patch.object(m,'docker',return_value=archive_bytes(content)):m.verify_layer_files(layer_state)
with patch.object(m,'docker',return_value=archive_bytes(b'X'*len(content))):
    try:m.verify_layer_files(layer_state);raise AssertionError('Changed layer accepted')
    except RuntimeError as e:assert str(e)=='SNAPSHOT_FILE_BYTES'
# Validate systemd's actual ordering-graph checker, without installing/starting units.
assert shutil.which('systemd-analyze'), 'systemd-analyze required for source proof'
rows=[{'unit':'docker.service','dropin':False,'name':'docker.service','text':'[Unit]\nDescription=fixture docker\n[Service]\nType=oneshot\nExecStart=/usr/bin/true\n'}, {'unit':'wo-recovery-network.service','dropin':False,'name':'wo-recovery-network.service','text':'[Unit]\nDescription=fixture firewall\nBefore=docker.service\n[Service]\nType=oneshot\nRemainAfterExit=yes\nExecStart=/usr/bin/true\n'}]
m.validate_units(rows)
cycle=copy.deepcopy(rows);cycle[1]['text']=cycle[1]['text'].replace('Before=docker.service','Before=docker.service\nAfter=docker.service')
try:m.validate_units(cycle);raise AssertionError('Systemd cycle accepted')
except RuntimeError:pass
print('SYSTEMD_GRAPH_PASS acyclic dependency accepted; deliberate cycle rejected; no service started')
# Rollback an accepted operation and refuse to overwrite third-party drift.
with tempfile.TemporaryDirectory() as td:
    d=Path(td);point=d/'point';point.mkdir()
    m.MAIN=d/'main';m.MAIN.write_bytes(b'main');m.MAIN_SHA=m.sha(b'main')
    m.FW=d/'firewall';m.NATIVE=d/'native';m.STATE=d/'state'
    m.SVC=d/'service';m.TIMER=d/'timer';m.BOOT=d/'boot-dropin'
    m.BOOT.write_bytes(m.BOOT_TEXT)
    m.SVC.write_bytes(m.SERVICE);m.TIMER.write_bytes(m.TIMING)
    (point/'firewall.before').write_bytes(b'old firewall');(point/'native.before').write_bytes(b'old native')
    m.FW.write_bytes(b'new firewall');m.NATIVE.write_bytes(b'new native')
    old_c={'Id':'old','Image':'same-image','Name':'/wo-cms-before','State':{'Running':False},'HostConfig':{'RestartPolicy':{'Name':'unless-stopped'}}}
    new_c={'Id':'new','Image':'preserved-image','Name':'/wo-cms','State':{'Running':True}}
    cs={'old':old_c,'new':new_c};calls=[]
    def fake_inspect(key):return cs[key]
    def fake_docker(*a,**kw):
        calls.append(a)
        if a[0]=='stop':cs[a[-1]]['State']['Running']=False
        elif a[0]=='start':cs[a[1]]['State']['Running']=True
        elif a[0]=='rename':cs[a[1]]['Name']='/'+a[2]
        return b''
    def check_file(path,digest=None):
        b=path.read_bytes();m.need(digest is None or m.sha(b)==digest,'SHA');return b
    s={'snapshot_image':'preserved-image','phase':'accepted','checkpoint':str(point),'tag':'fixture','new_id':'new','old':old_c,'peers':{'unchanged':True},'fw_after_sha':m.sha(b'new firewall'),'native_after_sha':m.sha(b'new native'),'modes':{str(m.FW):0o600,str(m.NATIVE):0o600}}
    with patch.object(m,'checked',side_effect=check_file),patch.object(m,'inspect',side_effect=fake_inspect),patch.object(m,'docker',side_effect=fake_docker),patch.object(m,'run',return_value=b''),patch.object(m,'private_ping'),patch.object(m,'wait_ping'),patch.object(m,'peers',return_value=s['peers']),patch.object(m.subprocess,'run') as process:
        process.return_value.returncode=1
        m.FW.write_bytes(b'external update')
        try:m.rollback(s);raise AssertionError('External drift overwritten')
        except RuntimeError:pass
        assert not calls and m.FW.read_bytes()==b'external update'
        m.FW.write_bytes(b'new firewall');m.rollback(s)
        assert m.FW.read_bytes()==b'old firewall' and m.NATIVE.read_bytes()==b'old native'
        assert old_c['Name']=='/wo-cms' and old_c['State']['Running'] and not new_c['State']['Running']
        assert json.loads(m.STATE.read_text())['phase']=='rolled_back'
        assert not m.SVC.exists() and not m.TIMER.exists() and not m.BOOT.exists()
print('CMS_EGRESS_SOURCE_PASS exact capabilities, preserved writable files, systemd cycle refusal, snapshot rollback, scoped guard, early L3 deny, all-ethernet L2 isolation, expiring destinations, exact rollback and drift refusal; Docker/root mocked, NOT production acceptance')
