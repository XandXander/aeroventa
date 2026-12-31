"""Offline root-operation regression checks; never contacts a VPS or a license service."""
import importlib.util, json, tempfile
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
# Rollback an accepted operation and refuse to overwrite third-party drift.
with tempfile.TemporaryDirectory() as td:
    d=Path(td);point=d/'point';point.mkdir()
    m.MAIN=d/'main';m.MAIN.write_bytes(b'main');m.MAIN_SHA=m.sha(b'main')
    m.FW=d/'firewall';m.NATIVE=d/'native';m.STATE=d/'state'
    m.SVC=d/'service';m.TIMER=d/'timer'
    m.SVC.write_bytes(m.SERVICE);m.TIMER.write_bytes(m.TIMING)
    (point/'firewall.before').write_bytes(b'old firewall');(point/'native.before').write_bytes(b'old native')
    m.FW.write_bytes(b'new firewall');m.NATIVE.write_bytes(b'new native')
    old_c={'Id':'old','Image':'same-image','Name':'/wo-cms-before','State':{'Running':False},'HostConfig':{'RestartPolicy':{'Name':'unless-stopped'}}}
    new_c={'Id':'new','Image':'same-image','Name':'/wo-cms','State':{'Running':True}}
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
    s={'phase':'accepted','checkpoint':str(point),'tag':'fixture','new_id':'new','old':old_c,'peers':{'unchanged':True},'fw_after_sha':m.sha(b'new firewall'),'native_after_sha':m.sha(b'new native'),'modes':{str(m.FW):0o600,str(m.NATIVE):0o600}}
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
        assert not m.SVC.exists() and not m.TIMER.exists()
print('CMS_EGRESS_SOURCE_PASS scoped guard, early L3 deny, all-ethernet L2 isolation, expiring destinations, exact rollback and drift refusal; Docker/root mocked, NOT production acceptance')
