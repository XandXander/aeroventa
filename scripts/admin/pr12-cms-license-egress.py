#!/usr/bin/python3
"""Owner-run CMS-only egress. Existing Docker/nft/systemd; never reads a license key."""
import ast, copy, datetime, difflib, fcntl, hashlib, http.client, ipaddress
import json, os, re, shlex, socket, stat, subprocess, sys, tempfile, time
from pathlib import Path
MAIN=Path('/root/WO_DEPLOY.py'); NATIVE=Path('/root/WO_DEPLOY_NATIVE.py')
FW=Path('/etc/wo-recovery-v2/web-out.nft'); BASE=Path('/srv/recovery/evidence')
STATE=BASE/'wo-cms-license-egress.json'
HELPER=Path('/usr/local/sbin/wo-cms-license-egress')
SVC=Path('/etc/systemd/system/wo-cms-license-refresh.service')
TIMER=Path('/etc/systemd/system/wo-cms-license-refresh.timer')
MAIN_SHA='c0cf3829f8103c769199bd7aa455f94e135bc9adb3554428b03a4df8c22e52b0'
NATIVE_SHA='6d10ed83220839d20bf2375790618abdd38abf64c37530587aad39bf12362679'
FW_SHA='48169fe036b377471e92c50b9101ebac1d6e1cb943d29e178f5e32217d4b3d45'
DOMAINS=('licensing.directus.com','telemetry.directus.io')
IP='172.19.255.254'; WAN='wo-web-out'; NET='wo-recovery'; BRIDGE='wo-web0'
PEERS={'wo-main-eis','wo-n8n-worker','wo-consult','wo-traefik-int'}
SERVICE=b'''[Unit]
Description=Refresh only Directus licensing HTTPS destination addresses
After=network-online.target wo-recovery-network.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I -B /usr/local/sbin/wo-cms-license-egress refresh
TimeoutStartSec=25
UMask=0077
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
CapabilityBoundingSet=CAP_NET_ADMIN
'''
TIMING=b'''[Unit]
Description=Refresh Directus licensing destinations before five-minute expiry
[Timer]
OnBootSec=10s
OnUnitActiveSec=60s
AccuracySec=5s
Unit=wo-cms-license-refresh.service
[Install]
WantedBy=timers.target
'''
def need(x,m):
    if not x: raise RuntimeError(m)
def sha(b): return hashlib.sha256(b).hexdigest()
def run(*a,data=None,timeout=25):
    p=subprocess.run(a,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    need(p.returncode==0,'COMMAND_FAILED '+Path(a[0]).name)
    return p.stdout
def docker(*a,**kw):return run('/usr/bin/docker','--host','unix:///run/docker.sock',*a,**kw)
def inspect(name):return json.loads(docker('inspect','--type','container',name))[0]
def checked(path,digest=None):
    s=path.lstat();need(path.resolve()==path and stat.S_ISREG(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,'UNTRUSTED_FILE '+str(path))
    b=path.read_bytes();need(digest is None or sha(b)==digest,'SHA_DRIFT '+str(path));return b
def atomic(path,data,mode=0o600):
    fd,name=tempfile.mkstemp(prefix='.av-cms-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),mode);f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
        fd=os.open(path.parent,os.O_DIRECTORY);os.fsync(fd);os.close(fd)
    finally:
        if os.path.exists(name):os.unlink(name)
    need(path.read_bytes()==data,'WRITE_READBACK '+str(path))
def record(s):atomic(STATE,(json.dumps(s,sort_keys=True,indent=2)+'\n').encode())
def load():return json.loads(checked(STATE))
def mount_list(d):return sorted((x['Type'],x.get('Name',''),x.get('Source',''),x['Destination'],bool(x['RW']),x.get('Propagation','')) for x in d['Mounts'])
def profile(d):return sha(json.dumps({'image':d['Image'],'config':d['Config'],'host':d['HostConfig'],'mounts':mount_list(d),'networks':{k:{'aliases':v.get('Aliases'),'priority':v.get('GwPriority',0),'ipam':v.get('IPAMConfig')} for k,v in d['NetworkSettings']['Networks'].items()}},sort_keys=True,separators=(',',':')).encode())
def native_patch(old):
    need("cms_receipt=DIR/" not in old,"EXISTING_CMS_NATIVE_GUARD")
    anchor=" need(set(wan['Containers'])==expected,'WAN_SCOPE')"
    need(old.count(anchor)==1,'NATIVE_ANCHOR_DRIFT')
    added=''' # Accepted CMS successor: exact identity/profile and enforced egress only.
 cms_receipt=DIR/'wo-cms-license-egress.json'
 if cms_receipt.exists():
  need(cms_receipt.resolve()==cms_receipt and cms_receipt.is_file() and cms_receipt.stat().st_uid==0 and not cms_receipt.stat().st_mode&0o077,'CMS_RECEIPT')
  cm=json.loads(cms_receipt.read_bytes());cd=inspect('wo-cms')
  need(cm['phase']=='accepted' and cd['Id']==cm['new_id'] and cd['State']['Running'] and profile_hash(cd)==cm['profile_hash'],'CMS_PROFILE')
  need(set(cd['NetworkSettings']['Networks'])=={NET,'wo-web-out'} and not cd['HostConfig']['Privileged'] and not cd['HostConfig']['PortBindings'],'CMS_NETWORK_SCOPE')
  ce=cd['NetworkSettings']['Networks']['wo-web-out']
  need(ce['IPAddress']==cm['wan_ip'] and ce['MacAddress']==cm['wan_mac'] and ce.get('GwPriority')==1,'CMS_ENDPOINT')
  need(dg(Path('/etc/wo-recovery-v2/web-out.nft').read_bytes())==cm['fw_after_sha'],'CMS_EGRESS_POLICY')
  need(dg(Path('/root/WO_DEPLOY.py').read_bytes())==cm['main_sha'],'CMS_MAIN_GUARD')
  for family,table,marker in [('inet','wo_web_out','av-cms-egress-deny'),('bridge','av_cms_isolation','av-cms-lateral-deny')]:
   rules=json.loads(run('/usr/sbin/nft','-j','list','table',family,table))['nftables']
   need(any(x.get('rule',{}).get('comment')==marker for x in rules),'CMS_KERNEL_POLICY')
  expected.add(cd['Id'])
'''
    after=old.replace(anchor,added+anchor);ast.parse(after)
    need(after.replace(added,'',1)==old,'NATIVE_NONSCOPED_DIFF');return after

def firewall(old,mac):
    need(re.fullmatch(r'02:ae:(?:[0-9a-f]{2}:){3}[0-9a-f]{2}',mac),'CMS_MAC')
    need('av_cms_' not in old and 'av-cms-' not in old,'EXISTING_CMS_POLICY')
    header='table inet wo_web_out {'
    need(old.count(header)==1,'NFT_TABLE_DRIFT')
    out=old.replace(header,header+'\n set av_cms_license_v4 { type ipv4_addr; flags timeout; timeout 5m; }',1)
    pattern=r'(chain forward\s*\{\s*type filter hook forward priority -15;\s*policy accept;)'
    need(len(re.findall(pattern,out))==1,'NFT_FORWARD_DRIFT')
    # Before same-bridge return and established allowances: no alternate egress.
    rules=f'''
  iifname "{BRIDGE}" ether saddr {mac} ip saddr {IP} oifname "eth0" ip daddr @av_cms_license_v4 tcp dport 443 ct state {{ new, established }} counter accept comment "av-cms-license-https"
  iifname "{BRIDGE}" ether saddr {mac} ip saddr {IP} oifname "eth0" ip daddr {{ 1.1.1.1, 8.8.8.8 }} udp dport 53 ct state {{ new, established }} counter accept comment "av-cms-dns"
  iifname "{BRIDGE}" ether saddr {mac} ip saddr {IP} oifname "eth0" ip daddr {{ 1.1.1.1, 8.8.8.8 }} tcp dport 53 ct state {{ new, established }} counter accept
  iifname "{BRIDGE}" ether saddr {mac} counter drop comment "av-cms-egress-deny"
  iifname "{BRIDGE}" ip saddr {IP} counter drop
'''
    out=re.sub(pattern,lambda m:m[1]+rules,out,count=1)
    out+=f'''
add table bridge av_cms_isolation
flush table bridge av_cms_isolation
table bridge av_cms_isolation {{
 chain forward {{
  type filter hook forward priority -310; policy accept;
  meta ibrname "{BRIDGE}" ether saddr {mac} counter drop comment "av-cms-lateral-deny"
  meta obrname "{BRIDGE}" ether daddr {mac} counter drop
 }}
}}
'''
    return out

def addresses():
    ips=set()
    for host in DOMAINS:
        rows=run('/usr/bin/getent','ahostsv4',host,timeout=6).decode().splitlines()
        found={x.split()[0] for x in rows if x.split()}
        need(found,'NO_PUBLIC_LICENSE_ADDRESS '+host)
        for v in found:
            a=ipaddress.ip_address(v);need(a.version==4 and a.is_global and v!='45.133.234.10','NONPUBLIC_LICENSE_ADDRESS')
        ips.update(found)
    need(0<len(ips)<=24,'LICENSE_ADDRESS_COUNT');return sorted(ips)
def refresh():
    s=load();need(s['phase']=='accepted','NOT_ACCEPTED')
    checked(HELPER,s['helper_sha']);checked(FW,s['fw_after_sha'])
    ips=addresses()
    script='flush set inet wo_web_out av_cms_license_v4\nadd element inet wo_web_out av_cms_license_v4 { '+', '.join(x+' timeout 5m' for x in ips)+' }\n'
    run('/usr/sbin/nft','-f','-',data=script.encode())
    print('CMS_LICENSE_DESTINATIONS_REFRESHED count='+str(len(ips)))
class Engine(http.client.HTTPConnection):
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX);self.sock.settimeout(35);self.sock.connect('/run/docker.sock')
def create(name,c):
    ver=docker('version','--format','{{.Server.APIVersion}}').decode().strip();need(re.fullmatch('1\\.[0-9]+',ver),'ENGINE_VERSION')
    h=Engine('localhost')
    try:
        h.request('POST','/v'+ver+'/containers/create?name='+name,json.dumps(c).encode(),{'Content-Type':'application/json'})
        r=h.getresponse();b=r.read();need(r.status==201,'CMS_CREATE_REJECTED');return json.loads(b)['Id']
    finally:h.close()
def payload(old,mac,tag):
    c=copy.deepcopy(old['Config']);h=copy.deepcopy(old['HostConfig']);c['Image']=old['Image']
    env=dict(x.split('=',1) for x in c['Env']);need(len(env)==len(c['Env']),'DUPLICATE_ENV')
    env.update(PUBLIC_URL='https://cms.aeroventa.ru',TELEMETRY='true')
    c['Env']=[k+'='+v for k,v in env.items()]
    c['Labels']=dict(c.get('Labels') or {});c['Labels']['com.aeroventa.cms-license']=tag
    h['Dns']=['8.8.8.8','1.1.1.1'];h['CapDrop']=sorted(set((h.get('CapDrop') or [])+['NET_RAW','NET_ADMIN']))
    h['Binds']=list(h.get('Binds') or [])
    covered={x.split(':')[1] for x in h['Binds']}|{x['Target'] for x in h.get('Mounts') or []}
    for m in old['Mounts']:
        if m['Destination'] not in covered and m['Type']!='tmpfs':
            need(m['Type']=='volume','UNREPRODUCIBLE_BIND')
            h['Binds'].append(m['Name']+':'+m['Destination']+(':rw' if m['RW'] else ':ro'))
    ep=old['NetworkSettings']['Networks'][NET]
    need(not ep.get('IPAMConfig'),'UNEXPECTED_PRIVATE_IPAM')
    aliases=[a for a in (ep.get('Aliases') or []) if a not in (old['Id'],old['Id'][:12])]
    c['HostConfig']=h;c['NetworkingConfig']={'EndpointsConfig':{NET:{'Aliases':list(dict.fromkeys(['wo-cms']+aliases))},WAN:{'GwPriority':1,'IPAMConfig':{'IPv4Address':IP},'MacAddress':mac}}}
    return c

def private_ping():
    h=Engine('localhost');h.connect=lambda:None
    h.sock=socket.socket(socket.AF_UNIX);h.sock.settimeout(5);h.sock.connect('/run/wo-directus.sock')
    try:h.request('GET','/server/ping');r=h.getresponse();need(r.status==200 and r.read().strip()==b'pong','CMS_PRIVATE_SOCKET')
    finally:h.close()
def wait_ping():
    for i in range(12):
        try:private_ping();return
        except Exception:
            if i==11:raise
            time.sleep(2)
def peers():
    out={}
    for name in sorted(PEERS):
        c=inspect(name);need(c['State']['Running'],'PEER_NOT_RUNNING '+name)
        out[name]=[c['Id'],c['State']['StartedAt'],profile(c)]
    return out

def verify(s,probes=False):
    checked(MAIN,MAIN_SHA);checked(NATIVE,s['native_after_sha']);checked(FW,s['fw_after_sha']);checked(HELPER,s['helper_sha'])
    d=inspect('wo-cms');need(d['Id']==s['new_id'] and d['State']['Running'] and d['Image']==s['old']['Image'],'CMS_IDENTITY')
    need(profile(d)==s['profile_hash'] and mount_list(d)==mount_list(s['old']),'CMS_PROFILE_MOUNTS')
    need(peers()==s['peers'],'OTHER_CONTAINER_CHANGED')
    need(set(d['NetworkSettings']['Networks'])=={NET,WAN},'CMS_NETWORKS')
    ep=d['NetworkSettings']['Networks'][WAN];need(ep['IPAddress']==IP and ep['MacAddress']==s['wan_mac'] and ep.get('GwPriority')==1,'CMS_ENDPOINT')
    for family,table,marker in [('inet','wo_web_out','av-cms-egress-deny'),('bridge','av_cms_isolation','av-cms-lateral-deny')]:
        j=json.loads(run('/usr/sbin/nft','-j','list','table',family,table))['nftables'];need(any(x.get('rule',{}).get('comment')==marker for x in j),'CMS_KERNEL_GUARD')
    private_ping()
    if probes:
        # No key, content, provider inference or administrative API calls.
        code="""const https=require('https'),net=require('net');
const targets=JSON.parse(process.argv[1]);
(async()=>{
for(const hostname of ['licensing.directus.com','telemetry.directus.io'])await new Promise((ok,no)=>{const q=https.get({hostname,family:4,path:hostname.startsWith('licensing.')?'/.well-known/jwks.json':'/v1/metrics',timeout:6000},r=>{const valid=r.socket.authorized&&r.statusCode<500&&r.statusCode>=200&&r.statusCode<300||r.socket.authorized&&[400,401,403,404,405].includes(r.statusCode);r.resume();r.on('end',()=>valid?ok():no(Error('TLS_OR_STATUS')))});q.on('timeout',()=>q.destroy(Error('TIMEOUT')));q.on('error',no)});
for(const [host,port] of targets)await new Promise((ok,no)=>{const q=net.connect({host,port});q.setTimeout(1000);q.on('connect',()=>{q.destroy();no(Error('FORBIDDEN_EGRESS'))});q.on('timeout',()=>{q.destroy();ok()});q.on('error',()=>ok())});
console.log('CMS_TLS_AND_NEGATIVE_EGRESS_OK')})().catch(()=>process.exit(1));"""
        tr=inspect('wo-traefik-int')['NetworkSettings']['Networks'][WAN]['IPAddress']
        result=docker('exec','wo-cms','node','-e',code,json.dumps([['1.1.1.1',443],['172.19.0.1',443],[tr,8443]]),timeout=22)
        need(b'CMS_TLS_AND_NEGATIVE_EGRESS_OK' in result,'CMS_EGRESS_PROOF')

def rollback(s):
    checked(MAIN,MAIN_SHA)
    need(s['phase'] in ('preparing','verifying','accepted','failed'),'ROLLBACK_PHASE')
    if not s.get('new_id'):
        ids=docker('ps','-aq','--filter','name=^/wo-cms$').decode().split()
        need(len(ids)<=1,'ROLLBACK_NAME_COLLISION')
        if ids:
            found=inspect(ids[0])
            if found['Id']!=s['old']['Id']:
                need(found['Config'].get('Labels',{}).get('com.aeroventa.cms-license')==s['tag'] and found['Image']==s['old']['Image'],'ROLLBACK_FOREIGN_CMS')
                s['new_id']=found['Id'];record(s)
    if s.get('new_id'):
        d=inspect(s['new_id']);need(d['Image']==s['old']['Image'],'ROLLBACK_CANDIDATE_ID')
    for path,key,backup in [(FW,'fw_after_sha','firewall.before'),(NATIVE,'native_after_sha','native.before')]:
        raw=path.read_bytes();before=(Path(s['checkpoint'])/backup).read_bytes()
        need(sha(raw) in (s[key],sha(before)),'EXTERNAL_DRIFT '+str(path))
    subprocess.run(['/usr/bin/systemctl','disable','--now',TIMER.name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if s.get('new_id'):
        docker('update','--restart=no',s['new_id'])
        if inspect(s['new_id'])['State']['Running']:docker('stop','--time','20',s['new_id'])
        if inspect(s['new_id'])['Name']=='/wo-cms':docker('rename',s['new_id'],'wo-cms-reverted-'+s['tag'])
    old=inspect(s['old']['Id'])
    if old['Name']!='/wo-cms':docker('rename',old['Id'],'wo-cms')
    docker('update','--restart='+s['old']['HostConfig']['RestartPolicy']['Name'],old['Id'])
    # Preserve old guard file metadata and byte-exact policy before restarting old CMS.
    for path,name in [(FW,'firewall.before'),(NATIVE,'native.before')]:atomic(path,(Path(s['checkpoint'])/name).read_bytes(),s['modes'][str(path)])
    run('/usr/sbin/nft','-f',str(FW))
    # A separate bridge table was created only by this operation.
    p=subprocess.run(['/usr/sbin/nft','list','table','bridge','av_cms_isolation'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if p.returncode==0:run('/usr/sbin/nft','delete','table','bridge','av_cms_isolation')
    if not inspect(old['Id'])['State']['Running']:docker('start',old['Id'])
    wait_ping();need(peers()==s['peers'],'ROLLBACK_PEER_DRIFT')
    for path,data in [(SVC,SERVICE),(TIMER,TIMING)]:
        if path.exists():need(path.read_bytes()==data,'ROLLBACK_UNIT_DRIFT');path.unlink()
    run('/usr/bin/systemctl','daemon-reload')
    s['phase']='rolled_back';record(s);print('CMS_EGRESS_ROLLED_BACK previous_container='+old['Id'][:12])

def apply():
    need(not STATE.exists(),'OPERATION_RECEIPT_EXISTS_NO_REPEAT')
    for p,h in [(MAIN,MAIN_SHA),(NATIVE,NATIVE_SHA),(FW,FW_SHA)]:checked(p,h)
    for p in (HELPER,SVC,TIMER):need(not p.exists(),'TARGET_ALREADY_EXISTS '+str(p))
    before_native=NATIVE.read_bytes();before_fw=FW.read_bytes();ast.parse(before_native)
    old=inspect('wo-cms');h=old['HostConfig'];e=dict(x.split('=',1) for x in old['Config']['Env'])
    need(old['State']['Running'] and set(old['NetworkSettings']['Networks'])=={NET} and h['NetworkMode']==NET,'CMS_BASELINE')
    need('com.aeroventa.cms-license' not in (old['Config'].get('Labels') or {}),'CMS_TRANSACTION_LABEL_EXISTS')
    for line in docker('diff',old['Id']).decode().splitlines():
        kind,_,path=line.partition(' ')
        need(path.startswith(('/tmp/','/directus/.cache/','/home/node/.cache/')) or kind=='C' and path in ('/tmp','/directus','/directus/.cache','/home','/home/node','/home/node/.cache'),'CMS_WRITABLE_LAYER_REQUIRES_PRESERVATION')
    need('12.1.1' in old['Config']['Image'] and not h['Privileged'] and not h['PortBindings'] and not h['PublishAllPorts'],'CMS_IMAGE_OR_PRIVILEGE')
    need(old['Config']['User'] in ('node','1000','1000:1000') and not h.get('CapAdd'),'CMS_NONROOT_CAPABILITIES')
    need(e.get('TELEMETRY')=='false' and e.get('PUBLIC_URL')=='http://wo-cms:8055','CMS_ENV_DRIFT')
    need(all(e.get(k,'') in ('','https://telemetry.directus.io') for k in ('TELEMETRY_URL','COMPLIANCE_URL')),'CUSTOM_TELEMETRY_TARGET')
    need(e.get('PROJECT_OWNER_ENABLED','true').lower()=='true','OWNER_REPORTING_DISABLED')
    need(h['Dns']==['127.0.0.1'],'CMS_DNS_DRIFT')
    wan=json.loads(docker('network','inspect',WAN))[0]
    need(not wan['Internal'] and not wan.get('EnableIPv6') and wan['Options'].get('com.docker.network.bridge.name')==BRIDGE,'WAN_PROFILE')
    need({v['Name'] for v in wan['Containers'].values()}==PEERS,'WAN_MEMBERS_DRIFT')
    need(len(wan['IPAM']['Config'])==1 and wan['IPAM']['Config'][0]['Subnet']=='172.19.0.0/16' and not wan['IPAM']['Config'][0].get('IPRange'),'WAN_IPAM')
    need(all(v['IPv4Address'].split('/')[0]!=IP for v in wan['Containers'].values()),'CMS_RESERVED_IP_OCCUPIED')
    # Existing accepted boot loader, not a second firewall manager.
    before=run('/usr/bin/systemctl','show','wo-recovery-network.service','-p','Before','--value').decode().split()
    need('docker.service' in before,'FIREWALL_NOT_ORDERED_BEFORE_DOCKER_NO_WRITE')
    dependency=run('/usr/bin/systemctl','show','docker.service','-p','Requires','--value').decode().split()
    need('wo-recovery-network.service' in dependency,'FIREWALL_NOT_REQUIRED_BY_DOCKER_NO_WRITE')
    need(run('/usr/bin/systemctl','is-enabled','wo-recovery-network.service').strip()==b'enabled','FIREWALL_BOOT_DISABLED')
    post=run('/usr/bin/systemctl','show','wo-recovery-network.service','-p','ExecStartPost','--value').decode()
    need(str(FW) in post,'FIREWALL_BOOT_LOADER_DRIFT')
    need(re.search(r'iifname "wo-web0" oifname "eth0" meta nfproto ipv4 tcp dport',before_fw.decode()),'UPLINK_DRIFT')
    private_ping();peer_state=peers();resolved=addresses()
    mac='02:ae:'+':'.join(old['Id'][i:i+2] for i in (0,2,4,6))
    need(all(v.get('MacAddress')!=mac for v in wan['Containers'].values()),'CMS_MAC_OCCUPIED')
    new_fw=firewall(before_fw.decode(),mac).encode();new_native=native_patch(before_native.decode()).encode()
    run('/usr/sbin/nft','-c','-f','-',data=new_fw)
    tag=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    point=Path(tempfile.mkdtemp(prefix='av-cms-license-'+tag+'-',dir=BASE));point.chmod(0o700)
    for name,b in [('firewall.before',before_fw),('native.before',before_native),('main.before',MAIN.read_bytes()),('container.before.json',json.dumps(old).encode()),('maintenance.py',Path(__file__).read_bytes())]:atomic(point/name,b)
    for name,b in [('firewall.after',new_fw),('native.after',new_native)]:atomic(point/name,b)
    s={'phase':'preparing','format':'AEROVENTA_CMS_EGRESS_V1','checkpoint':str(point),'tag':tag,'old':old,'new_id':None,'peers':peer_state,'main_sha':MAIN_SHA,'native_after_sha':sha(new_native),'fw_after_sha':sha(new_fw),'helper_sha':sha(Path(__file__).read_bytes()),'wan_ip':IP,'wan_mac':mac,'modes':{str(p):stat.S_IMODE(p.stat().st_mode) for p in (FW,NATIVE)}}
    record(s)
    print('BACKUP_VERIFIED '+str(point),flush=True)
    for name,a,b in [('native',before_native,new_native),('firewall',before_fw,new_fw)]:
        print(''.join(difflib.unified_diff(a.decode().splitlines(True),b.decode().splitlines(True),fromfile=name+':before',tofile=name+':after')),flush=True)
    print('CMS_CONFIG_DIFF PUBLIC_URL=https://cms.aeroventa.ru TELEMETRY=true DNS=8.8.8.8,1.1.1.1 DROP_CAPS=NET_RAW,NET_ADMIN WAN=172.19.255.254/wo-web-out',flush=True)
    print('ROLLBACK_COMMAND python3 -I -B '+shlex.quote(str(point/'maintenance.py'))+' rollback',flush=True)
    try:
        # Install the restrictive L2/L3 guards BEFORE creating any WAN endpoint.
        atomic(FW,new_fw,s['modes'][str(FW)]);run('/usr/sbin/nft','-f',str(FW))
        seed='add element inet wo_web_out av_cms_license_v4 { '+', '.join(x+' timeout 5m' for x in resolved)+' }\n'
        run('/usr/sbin/nft','-f','-',data=seed.encode())
        atomic(HELPER,Path(__file__).read_bytes());atomic(SVC,SERVICE,0o644);atomic(TIMER,TIMING,0o644)
        atomic(NATIVE,new_native,s['modes'][str(NATIVE)])
        # Retain the original container and original volumes; replace ONLY CMS.
        docker('update','--restart=no',old['Id']);docker('stop','--time','20',old['Id'])
        docker('rename',old['Id'],'wo-cms-before-license-'+tag)
        s['new_id']=create('wo-cms',payload(old,mac,tag));record(s)
        docker('start',s['new_id']);wait_ping()
        s['profile_hash']=profile(inspect('wo-cms'));s['phase']='verifying';record(s)
        verify(s,probes=True)
        s['phase']='accepted';record(s)
        run('/usr/bin/systemctl','daemon-reload');run('/usr/bin/systemctl','enable','--now',TIMER.name)
        refresh();verify(s)
        print(json.dumps({'state':'CMS_LICENSE_EGRESS_READY_OWNER_ACTIVATION_PENDING','checkpoint':str(point),'public_url':'https://cms.aeroventa.ru','https_hosts':DOMAINS,'dns_only':['8.8.8.8:53','1.1.1.1:53'],'https_addresses_expire_seconds':300,'refresh_seconds':60,'other_containers_unchanged':True,'main_guard_unchanged':True,'native_guard_extended_with_exact_cms_receipt':True,'license_key_read':False,'reader_restored':False}),flush=True)
    except BaseException:
        s['phase']='failed';record(s)
        rollback(s);raise

def main():
    need(sys.flags.isolated and os.geteuid()==0 and socket.gethostname().split('.')[0]=='yaygbkjqsl','WRONG_ROOT_HOST_OR_PYTHON_MODE')
    import resource
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    os.umask(0o077)
    os.environ.clear();os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',LC_ALL='C')
    need(len(sys.argv)==2 and sys.argv[1] in ('apply','refresh','rollback'),'MODE')
    if sys.argv[1]=='refresh':refresh();return
    with open('/run/wo-bridge-maint.lock','a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if sys.argv[1]=='apply':apply()
        else:
            s=load();need(sha(Path(__file__).read_bytes())==s['helper_sha'],'ROLLBACK_HELPER_DRIFT');rollback(s)
if __name__=='__main__':
    try:main()
    except Exception as e:
        # Never emit command stderr, container configuration or HTTP bodies.
        print('STOP '+str(e) if isinstance(e,RuntimeError) else 'STOP '+type(e).__name__,file=sys.stderr);sys.exit(1)
