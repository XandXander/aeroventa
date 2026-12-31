#!/usr/bin/python3
"""Owner-run CMS-only egress. Existing Docker/nft/systemd; never reads a license key."""
import ast, copy, datetime, difflib, fcntl, hashlib, http.client, ipaddress
import io, json, os, re, shlex, socket, stat, subprocess, sys, tarfile, tempfile, time
from urllib.parse import quote
from pathlib import Path
MAIN=Path('/root/WO_DEPLOY.py'); NATIVE=Path('/root/WO_DEPLOY_NATIVE.py')
FW=Path('/etc/wo-recovery-v2/web-out.nft'); BASE=Path('/srv/recovery/evidence')
STATE=BASE/'wo-cms-license-egress.json'
HELPER=Path('/usr/local/sbin/wo-cms-license-egress')
SVC=Path('/etc/systemd/system/wo-cms-license-refresh.service')
TIMER=Path('/etc/systemd/system/wo-cms-license-refresh.timer')
BOOT=Path('/etc/systemd/system/docker.service.d/80-wo-cms-firewall.conf')
BOOT_TEXT=b'[Unit]\nRequires=wo-recovery-network.service\nAfter=wo-recovery-network.service\n'
SOCKET_HELPER=Path('/usr/local/sbin/wo-directus')
SOCKET_HELPER_SHA='98ea194aaaa3a1735031318a742afbadfd482ff508184761460aabf1520ec11a'
CAPS={'CHOWN','DAC_OVERRIDE','FOWNER','FSETID','KILL','NET_BIND_SERVICE','SETGID','SETPCAP','SETUID'}
CAP_MASK=sum(1<<n for n in (0,1,3,4,5,6,7,8,10))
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
def run(*a,data=None,timeout=25,env=None):
    program=Path(a[0]).name
    operation=next((x for x in a[1:] if not x.startswith('-') and not x.startswith('unix:')),'request')
    try:p=subprocess.run(a,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,env=env)
    except subprocess.TimeoutExpired as e:raise OperationFailure(STAGE,program,operation,None,e.stderr or b'') from None
    if p.returncode:raise OperationFailure(STAGE,program,operation,p.returncode,p.stderr)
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
  need(cd['Image']==cm['snapshot_image'],'CMS_PRESERVED_LAYER_IMAGE')
  bp=Path('/etc/systemd/system/docker.service.d/80-wo-cms-firewall.conf')
  need(bp.is_file() and dg(bp.read_bytes())==cm['boot_sha'],'CMS_BOOT_DEPENDENCY')
  need('wo-recovery-network.service' in run('/usr/bin/systemctl','show','docker.service','-p','Requires','--value').decode().split(),'CMS_BOOT_REQUIREMENT')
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

def wan_identities():
    # Live neighbor endpoints are used only for the start window; WO_DEPLOY.py recreates Traefik WAN without IPAM/MAC.
    out={}
    for name in sorted(PEERS):
        c=inspect(name);need(c['State']['Running'],'PEER_NOT_RUNNING '+name)
        ep=(c.get('NetworkSettings') or {}).get('Networks',{}).get(WAN) or {}
        ip=ep.get('IPAddress') or '';mac=mac_text(ep.get('MacAddress'))
        need(ip and mac,'PEER_WAN_ENDPOINT '+name)
        out[name]={'ip':ip,'mac':mac}
    return out

def identity_sets(mac,identities):
    need(isinstance(identities,dict) and set(identities)==PEERS,'WAN_IDENTITY_SCOPE')
    macs={mac};ips={IP};net=ipaddress.ip_network('172.19.0.0/16')
    for name,ident in identities.items():
        peer_mac=mac_text(ident.get('mac'));peer_ip=ident.get('ip') or ''
        need(re.fullmatch(r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}',peer_mac) and peer_mac!=mac,'PEER_MAC '+name)
        addr=ipaddress.ip_address(peer_ip);need(addr.version==4 and addr in net and peer_ip!=IP,'PEER_IP '+name)
        need(peer_mac not in macs and peer_ip not in ips,'PEER_IDENTITY_COLLISION '+name)
        macs.add(peer_mac);ips.add(peer_ip)
    return ', '.join(sorted(macs)), ', '.join(sorted(ips,key=ipaddress.ip_address))

def firewall(old,mac):
    need(re.fullmatch(r'02:ae:(?:[0-9a-f]{2}:){3}[0-9a-f]{2}',mac),'CMS_MAC')
    need('av_cms_' not in old and 'av-cms-' not in old,'EXISTING_CMS_POLICY')
    header='table inet wo_web_out {'
    need(old.count(header)==1,'NFT_TABLE_DRIFT')
    out=old.replace(header,header+'\n set av_cms_license_v4 { type ipv4_addr; flags timeout; timeout 5m; }',1)
    pattern=r'(chain forward\s*\{\s*type filter hook forward priority -15;\s*policy accept;)'
    need(len(re.findall(pattern,out))==1,'NFT_FORWARD_DRIFT')
    # Permanent policy pins only the static CMS identity. Neighbor IP/MAC stay dynamic.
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

def start_guard(mac,identities):
    macs,ips=identity_sets(mac,identities)
    return f'''
add table inet av_cms_start
flush table inet av_cms_start
table inet av_cms_start {{
 chain forward {{
  type filter hook forward priority -20; policy accept;
  iifname "{BRIDGE}" ether saddr != {{ {macs} }} counter drop comment "av-cms-unknown-mac"
  iifname "{BRIDGE}" ip saddr != {{ {ips} }} counter drop comment "av-cms-unknown-ip"
 }}
}}
add table bridge av_cms_start_l2
flush table bridge av_cms_start_l2
table bridge av_cms_start_l2 {{
 chain forward {{
  type filter hook forward priority -320; policy accept;
  meta ibrname "{BRIDGE}" ether saddr != {{ {macs} }} counter drop comment "av-cms-unknown-l2"
 }}
}}
'''

def drop_start_guard():
    for family,table in (('inet','av_cms_start'),('bridge','av_cms_start_l2')):
        p=subprocess.run(['/usr/sbin/nft','list','table',family,table],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if p.returncode==0:run('/usr/sbin/nft','delete','table',family,table)

def prove_permanent_policy(mac):
    inet=run('/usr/sbin/nft','list','table','inet','wo_web_out').decode()
    bridge=run('/usr/sbin/nft','list','table','bridge','av_cms_isolation').decode()
    need(mac in inet and IP in inet,'KERNEL_CMS_IDENTITY')
    for marker in ('av-cms-license-https','av-cms-dns','av-cms-egress-deny'):
        need(marker in inet,'KERNEL_POLICY '+marker)
    need('av-cms-lateral-deny' in bridge,'KERNEL_POLICY av-cms-lateral-deny')
    need('av-cms-unknown-mac' not in inet and 'av-cms-unknown-ip' not in inet and 'av-cms-unknown-l2' not in bridge,'KERNEL_PERMANENT_PEER_PIN')

def prove_start_policy(mac,identities):
    macs,ips=identity_sets(mac,identities)
    prove_permanent_policy(mac)
    inet=run('/usr/sbin/nft','list','table','inet','av_cms_start').decode()
    bridge=run('/usr/sbin/nft','list','table','bridge','av_cms_start_l2').decode()
    need('av-cms-unknown-mac' in inet and 'av-cms-unknown-ip' in inet and 'av-cms-unknown-l2' in bridge,'KERNEL_START_GUARD')
    need(all(x in inet for x in macs.split(', ')) and all(x in inet for x in ips.split(', ')),'KERNEL_START_IDENTITY_SET')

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
    s=load();need(s['phase'] in ('verifying','accepted'),'NOT_ACCEPTED')
    checked(HELPER,s['helper_sha']);checked(FW,s['fw_after_sha'])
    ips=addresses()
    script='flush set inet wo_web_out av_cms_license_v4\nadd element inet wo_web_out av_cms_license_v4 { '+', '.join(x+' timeout 5m' for x in ips)+' }\n'
    run('/usr/sbin/nft','-f','-',data=script.encode())
    print('CMS_LICENSE_DESTINATIONS_REFRESHED count='+str(len(ips)))
class Engine(http.client.HTTPConnection):
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX);self.sock.settimeout(35);self.sock.connect('/run/docker.sock')
def engine_version():
    # Server API, not a guessed CLI version; GwPriority requires API >=1.48.
    d=json.loads(docker('version','--format','{{json .Server}}'))
    v=d['ApiVersion'];need(re.fullmatch(r'1\.[0-9]+',v),'ENGINE_VERSION')
    need(tuple(map(int,v.split('.')))>=(1,48),'ENGINE_API_NETWORK_PRIORITY_UNSUPPORTED')
    return {'Version':d['Version'],'ApiVersion':v,'MinAPIVersion':d.get('MinAPIVersion')}

def extracted_image_id(raw):
    ids=set(re.findall(r'(?m)^\s*(sha256:[0-9a-f]{64})\s*$',raw))
    need(len(ids)==1,'SNAPSHOT_IMAGE_ID');return ids.pop()

def image_info(image,optional=False):
    need(re.fullmatch(r'sha256:[0-9a-f]{64}',image),'IMAGE_ID_FORMAT')
    if optional:
        ver=engine_version()['ApiVersion'];h=Engine('localhost')
        try:
            h.request('GET','/v'+ver+'/images/'+image+'/json');r=h.getresponse();raw=r.read()
            if r.status==404:return None
            need(r.status==200,'SNAPSHOT_INSPECT_HTTP');d=json.loads(raw)
        finally:h.close()
    else:
        rows=json.loads(docker('image','inspect',image));need(len(rows)==1,'SNAPSHOT_INSPECT_COUNT');d=rows[0]
    need(d['Id']==image and d['RootFS']['Type']=='layers' and isinstance(d['RootFS']['Layers'],list),'SNAPSHOT_INSPECT_ID')
    return d

def snapshot_current(s,previous=None):
    # Default commit pauses safely. Do not use deprecated --pause/--time flags.
    raw=docker('commit','--message','AEROVENTA BUILD4 preserved CMS layer',s['old']['Id'],timeout=90).decode()
    fresh=extracted_image_id(raw);s['fresh_snapshot_image']=fresh;record(s)
    original=image_info(s['old']['Image']);current=image_info(fresh)
    layers=current['RootFS']['Layers'];base=original['RootFS']['Layers']
    need(layers[:len(base)]==base and len(layers)>len(base),'SNAPSHOT_LAYER_LINEAGE')
    chosen=fresh;reused=False
    if previous and previous.get('snapshot_image'):
        prior_id=extracted_image_id(previous['snapshot_image'])
        prior=image_info(prior_id,optional=True)
        # Compare the COMPLETE current Docker diff layer, including directories,
        # rather than assuming that two matching regular files prove equivalence.
        if prior and prior['RootFS']==current['RootFS'] and prior['Config']==current['Config']:
            chosen=prior_id;reused=True
    s.update(snapshot_image=chosen,snapshot_layers=layers,snapshot_reused=reused)
    record(s);print('CMS_SNAPSHOT_INSPECTED reused='+str(reused).lower(),flush=True)

def previous_operation(resume):
    if not resume:
        need(not STATE.exists(),'OPERATION_RECEIPT_EXISTS_USE_GUARDED_RESUME');return None
    raw=checked(STATE);d=json.loads(raw)
    need(d.get('phase')=='rolled_back' and d.get('format') in ('AEROVENTA_CMS_EGRESS_V2','AEROVENTA_CMS_EGRESS_V3','AEROVENTA_CMS_EGRESS_V4'),'RESUME_REQUIRES_ROLLED_BACK')
    point=Path(d['checkpoint']);st=point.lstat()
    need(point.resolve()==point and point.parent==BASE and stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o077,'RESUME_CHECKPOINT_SCOPE')
    checked(point/'maintenance.py',d['helper_sha'])
    checked(point/'main.before',MAIN_SHA);checked(point/'native.before',NATIVE_SHA);checked(point/'firewall.before',FW_SHA)
    return {'data':d,'raw':raw}

def preserve_receipt(previous):
    d=previous['data'];raw=previous['raw'];path=Path(d['checkpoint'])/'receipt.rolled_back.json'
    if path.exists():need(checked(path)==raw,'HISTORY_RECEIPT_DRIFT')
    else:atomic(path,raw)
    return {'path':str(path),'sha256':sha(raw),'checkpoint':d['checkpoint']}

def create(name,c):
    ver=engine_version()['ApiVersion']
    h=Engine('localhost')
    try:
        h.request('POST','/v'+ver+'/containers/create?name='+name,json.dumps(c).encode(),{'Content-Type':'application/json'})
        r=h.getresponse();b=r.read();need(r.status==201,'CMS_CREATE_REJECTED')
        d=json.loads(b);need(re.fullmatch(r'[0-9a-f]{64}',d.get('Id','')),'CMS_CREATE_ID_FORMAT');return d['Id']
    finally:h.close()
def payload(old,mac,tag,image=None):
    c=copy.deepcopy(old['Config']);h=copy.deepcopy(old['HostConfig']);c['Image']=image or old['Image']
    env=dict(x.split('=',1) for x in c['Env']);need(len(env)==len(c['Env']),'DUPLICATE_ENV')
    env.update(PUBLIC_URL='https://cms.aeroventa.ru',TELEMETRY='true')
    c['Env']=[k+'='+v for k,v in env.items()]
    c['Labels']=dict(c.get('Labels') or {});c['Labels']['com.aeroventa.cms-license']=tag
    h['Dns']=['8.8.8.8','1.1.1.1'] # Preserve CapAdd/CapDrop/SecurityOpt byte-for-value.
    h['Binds']=list(h.get('Binds') or [])
    covered={x.split(':')[1] for x in h['Binds']}|{x['Target'] for x in h.get('Mounts') or []}
    for m in old['Mounts']:
        if m['Destination'] not in covered and m['Type']!='tmpfs':
            need(m['Type']=='volume','UNREPRODUCIBLE_BIND')
            mode=[x for x in m.get('Mode','').split(',') if x and x not in ('rw','ro')]
            mode.insert(0,'rw' if m['RW'] else 'ro')
            h['Binds'].append(m['Name']+':'+m['Destination']+':'+','.join(mode))
    ep=old['NetworkSettings']['Networks'][NET]
    need(not ep.get('IPAMConfig'),'UNEXPECTED_PRIVATE_IPAM')
    aliases=[a for a in (ep.get('Aliases') or []) if a not in (old['Id'],old['Id'][:12])]
    c['HostConfig']=h;c['NetworkingConfig']={'EndpointsConfig':{NET:{'Aliases':list(dict.fromkeys(['wo-cms']+aliases))},WAN:{'GwPriority':1,'IPAMConfig':{'IPv4Address':IP},'MacAddress':mac}}}
    return c

def read_caps(container):
    js="const fs=require('fs'),s=fs.readFileSync('/proc/1/status','utf8'),o={};for(const k of ['CapBnd','CapEff','CapPrm','CapAmb','NoNewPrivs','Seccomp']){const r=s.match(new RegExp('^'+k+':\\\\s+(.*)$','m'));if(!r)process.exit(1);o[k]=r[1].trim()}console.log(JSON.stringify(o))"
    return json.loads(docker('exec',container,'node','-e',js))

def layer_inventory(old):
    changes=[]
    for row in docker('diff',old['Id']).decode().splitlines():
        kind,_,path=row.partition(' ')
        parents=('/directus','/directus/node_modules','/home','/home/node')
        roots=('/directus/node_modules/.cache','/directus/node_modules/.directus','/home/node/.pm2','/tmp')
        need(kind in ('A','C') and (kind=='C' and path in parents or any(path==r or path.startswith(r+'/') for r in roots)),'CMS_LAYER_SCOPE_DRIFT')
        changes.append(path)
    need(len(changes)<=128,'CMS_LAYER_SCOPE_TOO_LARGE')
    js="""const fs=require('fs'),crypto=require('crypto'),files=[],entries=[];
for(const p of JSON.parse(process.argv[1])){const t=fs.lstatSync(p);entries.push({path:p,kind:t.isFile()?'file':t.isDirectory()?'dir':'other',mode:t.mode&4095,uid:t.uid,gid:t.gid,mtime:Math.floor(t.mtimeMs/1000)});if(t.isFile()){if(t.size>33554432)process.exit(1);files.push({path:p,sha:crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex'),size:t.size,mode:t.mode&4095,uid:t.uid,gid:t.gid})}else if(!t.isDirectory())process.exit(1)}
const d='/home/node/.pm2/pids';if(fs.existsSync(d)&&fs.readdirSync(d).length)process.exit(1);
if(files.some(f=>f.path.startsWith('/home/node/.pm2/')&&/\\.(pid|sock)$/.test(f.path)))process.exit(1);
console.log(JSON.stringify({paths:JSON.parse(process.argv[1]),files,entries,pids_empty:true}));"""
    return json.loads(docker('exec',old['Id'],'node','-e',js,json.dumps(changes)))

def read_id_maps(old):
    pid=old['State']['Pid'];need(isinstance(pid,int) and pid>0,'UIDMAP_LIVE_PID')
    result={}
    for kind in ('uid','gid'):
        rows=[list(map(int,line.split())) for line in Path('/proc/'+str(pid)+'/'+kind+'_map').read_text().splitlines()]
        need(rows and all(len(row)==3 and row[2]>0 for row in rows),'UIDMAP_FORMAT')
        result[kind]=rows
    return result

def mapped_id(value,rows):
    matches=[host+value-inside for inside,host,count in rows if inside<=value<inside+count]
    need(len(matches)==1,'OWNER_OUTSIDE_UIDMAP');return matches[0]

def archive_entry(container,path,kind):
    if kind=='file':
        raw=docker('cp',container+':'+path,'-',timeout=30)
        with tarfile.open(fileobj=io.BytesIO(raw),mode='r:*') as a:
            members=a.getmembers();need(len(members)==1 and members[0].isfile(),'SNAPSHOT_FILE_TYPE')
            t=members[0];data=a.extractfile(t).read()
            return {'uid':t.uid,'gid':t.gid,'mode':t.mode,'mtime':int(t.mtime),'size':t.size,'sha':sha(data),'kind':'file','pax':t.pax_headers}
    # Read only the first directory header and close the stream: no media scan.
    ver=engine_version()['ApiVersion'];h=Engine('localhost');r=None
    try:
        h.request('GET','/v'+ver+'/containers/'+container+'/archive?path='+quote(path,safe=''))
        r=h.getresponse();need(r.status==200,'DIRECTORY_ARCHIVE_HTTP')
        with tarfile.open(fileobj=r,mode='r|') as a:
            t=a.next();need(t is not None and t.isdir(),'DIRECTORY_ARCHIVE_TYPE')
            return {'uid':t.uid,'gid':t.gid,'mode':t.mode,'mtime':int(t.mtime),'kind':'dir','pax':t.pax_headers}
    finally:
        if r is not None:r.close()
        h.close()

def verify_layer_files(s):
    inv=s['layer_inventory'];need(inv['pids_empty'],'STALE_PM2_STATE')
    maps=s.get('id_maps') or read_id_maps(s['old']);files={f['path']:f for f in inv['files']}
    entries=inv.get('entries') or [dict(f,kind='file') for f in inv['files']]
    issues=[];proof=[]
    for f in entries:
        path=f['path'];before=archive_entry(s['old']['Id'],path,f['kind']);after=archive_entry(s['new_id'],path,f['kind'])
        expected={'uid':mapped_id(f['uid'],maps['uid']),'gid':mapped_id(f['gid'],maps['gid']),'mode':f['mode'],'kind':f['kind']}
        if 'mtime' in f:expected['mtime']=f['mtime']
        if f['kind']=='file':expected.update(size=files[path]['size'],sha=files[path]['sha'])
        bad=[k for k,v in expected.items() if before.get(k)!=v or after.get(k)!=v]
        if before!=after:bad.append('archive_metadata_or_bytes')
        if bad:issues.append({'path':path,'fields':bad,'original':before,'candidate':after,'expected':expected})
        proof.append({'path':path,'kind':f['kind'],'uid_host':after['uid'],'gid_host':after['gid'],'mode':after['mode'],'sha':after.get('sha')})
    if issues:print(json.dumps({'CMS_LAYER_ISSUES':issues},sort_keys=True),flush=True)
    need(not issues,'SNAPSHOT_LAYER_BYTES_OR_EFFECTIVE_OWNER_DRIFT')
    print(json.dumps({'CMS_LAYER_PROVEN':proof,'uid_map':maps['uid'],'gid_map':maps['gid']},sort_keys=True),flush=True)
    return proof

def effective_oom(value):
    # docker-v29.1.3 daemon_unix.go adaptContainerSettings: nil defaults to false.
    need(value is None or type(value) is bool,'OOM_BOOLEAN_TYPE')
    return False if value is None else value


def validate_payload(old,c,created=False):
    h=c['HostConfig'];oh=old['HostConfig']
    for k in set(oh)|set(h):
        if k=='OomKillDisable':need(effective_oom(h.get(k))==effective_oom(oh.get(k)),'CMS_OOM_BEHAVIOR_DRIFT')
        elif k not in ('Dns','Binds'):need(h.get(k)==oh.get(k),'CMS_HOST_CONFIG_DRIFT '+k)
    need(h.get('CapAdd')==oh.get('CapAdd') and h.get('CapDrop')==oh.get('CapDrop'),'CMS_CAPABILITIES_NOT_PRESERVED')
    env=dict(x.split('=',1) for x in c['Env']);before=dict(x.split('=',1) for x in old['Config']['Env'])
    need({k:v for k,v in env.items() if k not in ('PUBLIC_URL','TELEMETRY')}=={k:v for k,v in before.items() if k not in ('PUBLIC_URL','TELEMETRY')},'CMS_ENV_NONSCOPED_DIFF')
    need(env['PUBLIC_URL']=='https://cms.aeroventa.ru' and env['TELEMETRY']=='true','CMS_ENV_TARGET')

def unit_preflight():
    rows=[]
    for unit in ('docker.service','wo-recovery-network.service'):
        fragment=run('/usr/bin/systemctl','show',unit,'-p','FragmentPath','--value').decode().strip()
        drops=shlex.split(run('/usr/bin/systemctl','show',unit,'-p','DropInPaths','--value').decode())
        need(fragment and len(drops)<=32,'SYSTEMD_UNIT_SOURCE')
        for n,value in enumerate([fragment]+drops):
            path=Path(value).resolve();b=checked(path);need(len(b)<262144,'SYSTEMD_UNIT_SOURCE_SIZE')
            rows.append({'unit':unit,'dropin':n>0,'path':str(path),'name':Path(value).name,'sha':sha(b),'text':b.decode()})
    validate_units(rows)
    return rows

def validate_units(rows):
    # No services or test stack are started. Verify staged copies of the REAL units.
    with tempfile.TemporaryDirectory(prefix='av-cms-systemd-') as name:
        stage=Path(name)
        for row in rows:
            target=stage/(row['unit']+'.d')/row['name'] if row['dropin'] else stage/row['unit']
            target.parent.mkdir(parents=True,exist_ok=True);target.write_text(row['text'])
        target=stage/'docker.service.d'/BOOT.name;target.parent.mkdir(exist_ok=True);target.write_bytes(BOOT_TEXT)
        env=dict(os.environ,SYSTEMD_UNIT_PATH=str(stage)+':')
        run('/usr/bin/systemd-analyze','verify',str(stage/'docker.service'),str(stage/'wo-recovery-network.service'),env=env,timeout=30)

def verify_unit_files(rows):
    for row in rows:checked(Path(row['path']),row['sha'])

def daemon_identity():
    raw=run('/usr/bin/systemctl','show','docker.service','-p','ExecMainPID','-p','ActiveEnterTimestampMonotonic').decode()
    return dict(line.split('=',1) for line in raw.splitlines() if '=' in line)

def verify_units(s):
    verify_unit_files(s['unit_files']);checked(BOOT,sha(BOOT_TEXT))
    req=run('/usr/bin/systemctl','show','docker.service','-p','Requires','--value').decode().split()
    after=run('/usr/bin/systemctl','show','docker.service','-p','After','--value').decode().split()
    need('wo-recovery-network.service' in req and 'wo-recovery-network.service' in after,'SYSTEMD_FIREWALL_REQUIREMENT')
    if 'docker_runtime' in s:need(daemon_identity()==s['docker_runtime'],'DOCKER_DAEMON_RESTARTED')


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
    d=inspect('wo-cms');need(d['Id']==s['new_id'] and d['State']['Running'] and d['Image']==(s.get('snapshot_image') or s['old']['Image']),'CMS_IDENTITY')
    need(profile(d)==s['profile_hash'] and mount_list(d)==mount_list(s['old']),'CMS_PROFILE_MOUNTS')
    need(d['HostConfig'].get('CapAdd')==s['old']['HostConfig'].get('CapAdd') and d['HostConfig'].get('CapDrop')==s['old']['HostConfig'].get('CapDrop'),'CAPABILITIES_CHANGED')
    need(read_caps(d['Id'])==s['caps_status'],'CAPABILITY_STATUS_CHANGED')
    if s.get('id_maps'):need(read_id_maps(d)==s['id_maps'],'USER_NAMESPACE_MAPPING_CHANGED')
    if s.get('socket_helper_sha'):checked(SOCKET_HELPER,s['socket_helper_sha'])
    verify_units(s)
    need(peers()==s['peers'],'OTHER_CONTAINER_CHANGED')
    need(set(d['NetworkSettings']['Networks'])=={NET,WAN},'CMS_NETWORKS')
    ep=d['NetworkSettings']['Networks'][WAN];need(ep['IPAddress']==IP and ep['MacAddress']==s['wan_mac'] and ep.get('GwPriority')==1,'CMS_ENDPOINT')
    prove_permanent_policy(s['wan_mac'])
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

def reset_cms_proxy(s):
    checked(SOCKET_HELPER,s.get('socket_helper_sha',SOCKET_HELPER_SHA))
    need(run('/usr/bin/systemctl','is-active','wo-directus.socket').strip()==b'active','PRIVATE_CMS_SOCKET_NOT_ACTIVE')
    run('/usr/bin/systemctl','stop','wo-directus.service')


def retained_candidate(previous,old,layer,mac):
    need(previous is not None and previous['data'].get('new_id'),'RESUME_REQUIRES_RETAINED_CANDIDATE')
    prior=previous['data'];d=inspect(prior['new_id'])
    need(not d['State']['Running'] and d['State']['StartedAt']=='0001-01-01T00:00:00Z','RETAINED_CANDIDATE_WAS_STARTED')
    need(d['Config'].get('Labels',{}).get('com.aeroventa.cms-license')==prior['tag'],'RETAINED_CANDIDATE_LABEL')
    need(d['Name']=='/wo-cms-stage-'+prior['tag'],'RETAINED_CANDIDATE_NAME')
    image=image_info(prior['snapshot_image']);base=image_info(old['Image'])
    need(d['Image']==image['Id'] and image['RootFS']['Layers']==prior['snapshot_layers'] and image['RootFS']['Layers'][:len(base['RootFS']['Layers'])]==base['RootFS']['Layers'],'RETAINED_IMAGE_LINEAGE')
    expected=payload(old,mac,prior['tag'],image['Id'])
    compare=copy.deepcopy(old)
    need(d['HostConfig']['RestartPolicy']=={'Name':'no','MaximumRetryCount':0},'RETAINED_ROLLBACK_RESTART_POLICY')
    # Only this explicit rolled-back, never-started candidate may currently be no.
    compare['HostConfig']['RestartPolicy']=d['HostConfig']['RestartPolicy']
    validate_payload(compare,{'HostConfig':d['HostConfig'],'Env':d['Config']['Env']},created=True)
    want={k:v for k,v in expected.items() if k not in ('HostConfig','NetworkingConfig')}
    need(d['Config']==want,'RETAINED_CONFIG_DRIFT')
    need(mount_list(d)==mount_list(old),'RETAINED_MOUNT_DRIFT')
    need(set(d['NetworkSettings']['Networks'])=={NET,WAN},'RETAINED_NETWORK_SCOPE')
    ep=d['NetworkSettings']['Networks'][WAN]
    need(ep.get('GwPriority')==1 and ep['IPAMConfig']['IPv4Address']==IP and ep['MacAddress']==mac,'RETAINED_WAN_ENDPOINT')
    maps=read_id_maps(old)
    evidence={'old':old,'new_id':d['Id'],'id_maps':maps,'layer_inventory':layer}
    verify_layer_files(evidence)
    return d,image,maps

def restart_argument(policy):
    name=policy['Name'];need(name in ('no','always','unless-stopped','on-failure'),'RESTART_POLICY')
    return name+(':'+str(policy['MaximumRetryCount']) if name=='on-failure' and policy.get('MaximumRetryCount') else '')

STAGE='entry'
def same_effective_profile(a,b):
    a=copy.deepcopy(a);b=copy.deepcopy(b)
    a['HostConfig']['OomKillDisable']=effective_oom(a['HostConfig'].get('OomKillDisable'))
    b['HostConfig']['OomKillDisable']=effective_oom(b['HostConfig'].get('OomKillDisable'))
    return profile(a)==profile(b)

class OperationFailure(RuntimeError):
    def __init__(self,stage,program,operation,code,stderr=b''):
        self.details={'stage':stage,'program':program,'operation':operation,'returncode':code,'stderr_sha256':sha(stderr)}
        super().__init__('OPERATION_FAILED '+program+' '+operation)
def safe_error(e):
    if hasattr(e,'details'):return dict(e.details,type=type(e).__name__)
    return {'stage':STAGE,'type':type(e).__name__,'returncode':None,'guard':str(e) if isinstance(e,RuntimeError) else None}
def mark(value,s=None):
    global STAGE
    STAGE=value
    if s is not None:s['stage']=value;record(s)
def backend_ping(cid):
    js="const h=require('http');const q=h.get('http://127.0.0.1:8055/server/ping',r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>process.exit(r.statusCode===200&&b.trim()==='pong'?0:1))});q.setTimeout(2500,()=>q.destroy());q.on('error',()=>process.exit(1))"
    last=None
    for n in range(12):
        try:docker('exec',cid,'node','-e',js,timeout=5);return
        except Exception as e:
            if last is None:last=e
            if n<11:time.sleep(2)
    raise last

def archive_history(s,raw,kind):
    p=Path(s['checkpoint'])/('receipt.'+kind+'.'+sha(raw)[:16]+'.json')
    if p.exists():need(checked(p)==raw,'IMMUTABLE_HISTORY_DRIFT')
    else:atomic(p,raw)
    return {'path':str(p),'sha256':sha(raw)}

def mac_text(value):
    if value in (None,''):return ''
    if isinstance(value,(bytes,bytearray)):value=value.decode()
    text=str(value).strip().lower()
    need(text=='' or re.fullmatch(r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}',text),'MAC_FORMAT')
    return text

def docker_root_dir():
    info=json.loads(docker('info','--format','{{json .}}'))
    root=Path(info['DockerRootDir'])
    need(root.is_absolute() and root.resolve()==root and str(root).startswith('/var/lib/docker'),'DOCKER_ROOT_DIR')
    return root

def persisted_endpoint(cid,network):
    # docker-v29.1.3 stores DesiredMacAddress separately; inspect omits it and STOP clears operational MAC.
    need(re.fullmatch(r'[0-9a-f]{64}',cid),'CONTAINER_ID_FORMAT')
    path=docker_root_dir()/'containers'/cid/'config.v2.json'
    raw=checked(path)
    data=json.loads(raw)
    need(data.get('ID')==cid,'PERSISTED_CONTAINER_ID')
    nets=((data.get('NetworkSettings') or {}).get('Networks') or {})
    ep=nets.get(network) or {}
    ipam=ep.get('IPAMConfig') if isinstance(ep.get('IPAMConfig'),dict) else {}
    return {'DesiredMacAddress':mac_text(ep.get('DesiredMacAddress')),'IPAMConfig_IPv4Address':ipam.get('IPv4Address'),'GwPriority':ep.get('GwPriority'),'MacAddress':mac_text(ep.get('MacAddress')),'IPAddress':ep.get('IPAddress') or ''}

def configured_wan_endpoint(cid,inspect_ep,mac):
    persisted=persisted_endpoint(cid,WAN)
    ipam=(inspect_ep.get('IPAMConfig') or {}) if isinstance(inspect_ep.get('IPAMConfig'),dict) else {}
    mismatches=[]
    if persisted['DesiredMacAddress']!=mac:mismatches.append('desired_mac')
    if persisted['IPAMConfig_IPv4Address']!=IP:mismatches.append('persisted_ipam')
    if inspect_ep.get('GwPriority')!=1:mismatches.append('inspect_gwpriority')
    if ipam.get('IPv4Address')!=IP:mismatches.append('inspect_ipam')
    if persisted['GwPriority'] not in (None,1) and persisted['GwPriority']!=1:mismatches.append('persisted_gwpriority')
    need(not mismatches,'CURRENT_ENDPOINT '+','.join(mismatches))
    return persisted

def runtime_wan_endpoint(inspect_ep,mac):
    mismatches=[]
    if inspect_ep.get('IPAddress')!=IP:mismatches.append('runtime_ip')
    if mac_text(inspect_ep.get('MacAddress'))!=mac:mismatches.append('runtime_mac')
    if inspect_ep.get('GwPriority')!=1:mismatches.append('runtime_gwpriority')
    need(not mismatches,'RUNTIME_ENDPOINT '+','.join(mismatches))

def prove_proxy_namespace(cms):
    pid=cms['State']['Pid'];need(isinstance(pid,int) and pid>1,'CMS_NAMESPACE_PID')
    proxy=run('/usr/bin/systemctl','show','wo-directus.service','-p','MainPID','--value').decode().strip()
    need(proxy.isdigit() and int(proxy)>1,'PROXY_MAINPID')
    cms_ns=Path('/proc/'+str(pid)+'/ns/net').stat().st_ino
    proxy_ns=Path('/proc/'+proxy+'/ns/net').stat().st_ino
    host_ns=Path('/proc/1/ns/net').stat().st_ino
    need(cms_ns==proxy_ns and cms_ns!=host_ns,'PROXY_NAMESPACE_INODE')

def original_backend():
    old=inspect('wo-cms')
    need(old['Id'].startswith('095c3f4bc4dc') and old['Name']=='/wo-cms' and old['State']['Running'] and not old['State'].get('Paused'),'ORIGINAL_IDENTITY')
    need(old['Config']['Image']=='directus/directus:12.1.1' and set(old['NetworkSettings']['Networks'])=={NET} and not old['HostConfig']['Privileged'] and not old['HostConfig']['PortBindings'],'ORIGINAL_PROFILE')
    need({m['Destination'] for m in old['Mounts']}=={'/directus/uploads'},'ORIGINAL_MOUNTS')
    checked(SOCKET_HELPER,SOCKET_HELPER_SHA)
    backend_ping(old['Id']);return old

def prove_candidate_stopped(cid):
    need(re.fullmatch(r'[0-9a-f]{64}',cid),'CANDIDATE_ID_FORMAT')
    d=inspect(cid)
    need(d['Id']==cid and not d['State'].get('Running') and not d['State'].get('Paused'),'CANDIDATE_NOT_STOPPED')
    need((d.get('HostConfig') or {}).get('RestartPolicy',{}).get('Name')=='no','CANDIDATE_RESTART_ENABLED')
    return d

def verify_owned_operation_files(previous,mode):
    # Prove every operation-owned artifact before any recovery/rollback mutation.
    point=Path(previous['checkpoint'])
    need(point.resolve()==point and point.parent==BASE,'PRIOR_CHECKPOINT_SCOPE')
    checked(MAIN,MAIN_SHA)
    helper_sha=previous.get('socket_helper_sha') or SOCKET_HELPER_SHA
    need(sha(checked(SOCKET_HELPER)) in {SOCKET_HELPER_SHA,helper_sha},'OWNED_PROXY_DRIFT')
    for path,name,after_key in ((FW,'firewall.before','fw_after_sha'),(NATIVE,'native.before','native_after_sha')):
        before=checked(point/name);current=checked(path);allowed={sha(before),FW_SHA if path==FW else NATIVE_SHA}
        if previous.get(after_key):allowed.add(previous[after_key])
        need(sha(current) in allowed,'OWNED_FILE_DRIFT '+str(path))
    for path,data in ((SVC,SERVICE),(TIMER,TIMING),(BOOT,BOOT_TEXT)):
        if path.exists():need(checked(path)==data,'OWNED_UNIT_DRIFT '+str(path))
    if HELPER.exists():
        allowed={sha(Path(__file__).read_bytes())}
        if previous.get('helper_sha'):allowed.add(previous['helper_sha'])
        need(sha(checked(HELPER)) in allowed,'OWNED_HELPER_DRIFT')
    if mode=='rollback':
        need(previous.get('new_id'),'ROLLBACK_CANDIDATE_ID')
    return point

def complete_owned_rollback_tail(previous):
    # Finish only matching leftover V4 files/units. Do not replay a completed rollback.
    point=verify_owned_operation_files(previous,'recovery')
    prove_candidate_stopped(previous['new_id'])
    for path,name in ((FW,'firewall.before'),(NATIVE,'native.before')):
        before=checked(point/name);current=checked(path)
        if current!=before:atomic(path,before,stat.S_IMODE(path.stat().st_mode))
    if sha(checked(FW))!=FW_SHA:atomic(FW,checked(point/'firewall.before'),stat.S_IMODE(FW.stat().st_mode))
    prove_candidate_stopped(previous['new_id'])
    run('/usr/sbin/nft','-f',str(FW))
    p=subprocess.run(['/usr/sbin/nft','list','table','bridge','av_cms_isolation'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if p.returncode==0:run('/usr/sbin/nft','delete','table','bridge','av_cms_isolation')
    drop_start_guard()
    checked(SOCKET_HELPER,SOCKET_HELPER_SHA)
    for path,data in ((SVC,SERVICE),(TIMER,TIMING),(BOOT,BOOT_TEXT)):
        if path.exists():
            need(checked(path)==data,'RECOVERY_OWNED_UNIT_DRIFT')
            if path==TIMER:run('/usr/bin/systemctl','disable','--now',TIMER.name)
            path.unlink()
    if HELPER.exists():
        if previous.get('helper_sha'):checked(HELPER,previous['helper_sha'])
        HELPER.unlink()
    run('/usr/bin/systemctl','daemon-reload')

def recover_original_access(previous,raw):
    mark('recovery.original_backend')
    old=original_backend()
    if previous.get('old',{}).get('Id'):need(old['Id']==previous['old']['Id'],'ORIGINAL_ID_DRIFT')
    if previous.get('phase')=='failed':
        mark('recovery.rollback_tail')
        complete_owned_rollback_tail(previous)
        old=original_backend()
    mark('recovery.private_socket')
    reset_cms_proxy({'socket_helper_sha':SOCKET_HELPER_SHA});wait_ping();prove_proxy_namespace(inspect('wo-cms'))
    if previous.get('phase')=='failed':
        previous['original_access_recovered']=True
        previous['recovery_history']=archive_history(previous,raw,'failed_original')
        previous['phase']='rolled_back'
        record(previous)
        archive_history(previous,checked(STATE),'rolled_back')
        print('CMS_ORIGINAL_PRIVATE_ACCESS_RESTORED',flush=True)
    else:
        print('CMS_ORIGINAL_PRIVATE_ACCESS_PROVEN',flush=True)
    return old

def license_set_lifetime():
    data=json.loads(run('/usr/sbin/nft','-j','list','set','inet','wo_web_out','av_cms_license_v4'))
    flags=[];timeout=None;found=[]
    for row in data.get('nftables',[]):
        payload=row.get('set')
        if not payload:continue
        flags=payload.get('flags') or [];timeout=payload.get('timeout')
        for item in payload.get('elem') or []:found.append(item)
    need('timeout' in flags and timeout==300,'REFRESH_SET_TIMEOUT')
    need(found,'REFRESH_SET_EMPTY')
    lifetimes=[]
    for item in found:
        need(isinstance(item,dict) and isinstance(item.get('elem'),dict),'REFRESH_SET_ELEM_FORMAT')
        elem=item['elem'];expires=elem.get('expires');addr=elem.get('val')
        need(isinstance(addr,str) and ipaddress.ip_address(addr).version==4,'REFRESH_SET_ADDRESS')
        need(isinstance(expires,int) and 0<expires<=300,'REFRESH_SET_EXPIRES')
        if 'timeout' in elem:need(elem['timeout']==300,'REFRESH_ELEM_TIMEOUT')
        lifetimes.append({'address':addr,'expires_sec':expires,'timeout_sec':elem.get('timeout',timeout)})
    return lifetimes

def timer_object_path(unit):
    raw=run('/usr/bin/busctl','call','org.freedesktop.systemd1','/org/freedesktop/systemd1','org.freedesktop.systemd1.Manager','GetUnit','s',unit).decode().strip()
    matched=re.fullmatch(r'o "(/org/freedesktop/systemd1/unit/[A-Za-z0-9_]+)"',raw)
    need(matched,'TIMER_OBJECT_PATH')
    return matched.group(1)

def timer_next_monotonic_usec(unit):
    # systemd v255 systemctl show formats *USec* as a timespan; typed D-Bus keeps uint64 microseconds.
    path=timer_object_path(unit)
    raw=run('/usr/bin/busctl','--json=short','get-property','org.freedesktop.systemd1',path,'org.freedesktop.systemd1.Timer','NextElapseUSecMonotonic').decode().strip()
    data=json.loads(raw)
    need(isinstance(data,dict) and data.get('type')=='t' and isinstance(data.get('data'),int) and not isinstance(data.get('data'),bool),'REFRESH_TIMER_DBUS_TYPE')
    need(0<data['data']<2**64,'REFRESH_TIMER_NEXT')
    return data['data']

def refresh_restricted():
    run('/usr/bin/systemctl','start','wo-cms-license-refresh.service')
    result=run('/usr/bin/systemctl','show','wo-cms-license-refresh.service','-p','Result','-p','ExecMainStatus','--value').decode().splitlines()
    need(len(result)>=2 and result[0]=='success' and result[1]=='0','REFRESH_SERVICE_RESULT')
    timer=run('/usr/bin/systemctl','show',TIMER.name,'-p','ActiveState','-p','SubState','-p','UnitFileState').decode()
    need('ActiveState=active' in timer and 'UnitFileState=enabled' in timer and 'SubState=waiting' in timer,'REFRESH_TIMER_STATE')
    next_mono=timer_next_monotonic_usec(TIMER.name)
    now_mono=time.clock_gettime_ns(time.CLOCK_MONOTONIC)//1000
    remain=next_mono-now_mono
    need(0<remain<=(60+5)*1_000_000+2_000_000,'REFRESH_TIMER_REMAINING')
    next_utc=(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(microseconds=remain)).replace(microsecond=0).isoformat()
    lifetimes=license_set_lifetime()
    return {'service':result,'timer_waiting':True,'next_elapse_usec_monotonic':next_mono,'remain_usec':remain,'next_fire_utc':next_utc,'set_lifetimes':lifetimes}

def runtime_layer(d,point,label):
    # Pause first so diff/archive/readback are contemporaneous; never rebuild a container/image.
    roots=('/directus/node_modules/.cache','/directus/node_modules/.directus','/home/node/.pm2','/tmp')
    parents={'/directus','/directus/node_modules','/home','/home/node'}
    target=point/(label+'.writable.tar')
    paused=False;primary=None;cleanup=None;changes=[]
    try:
        live=inspect(d['Id'])
        if live['State']['Running']:
            need(not live['State'].get('Paused'),'RUNTIME_ALREADY_PAUSED')
            docker('pause',d['Id']);paused=True
        for row in docker('diff',d['Id']).decode().splitlines():
            kind,_,path=row.partition(' ')
            need(kind in ('A','C','D') and (kind=='C' and path in parents or any(path==r or path.startswith(r+'/') for r in roots)),'RUNTIME_LAYER_SCOPE_DRIFT')
            changes.append({'kind':kind,'path':path})
        need(len(changes)<=512,'RUNTIME_LAYER_SIZE_DRIFT')
        need(live['GraphDriver']['Name']=='overlay2','RUNTIME_LAYER_DRIVER')
        upper=Path(live['GraphDriver']['Data']['UpperDir'])
        need(upper.is_absolute() and upper.resolve()==upper and upper.name=='diff' and str(upper).startswith('/var/lib/docker/100000.100000/overlay2/'),'RUNTIME_LAYER_PATH')
        run('/usr/bin/tar','--numeric-owner','--acls','--xattrs','--one-file-system','-cf',str(target),'-C',str(upper),'.',timeout=60)
    except BaseException as e:primary=e
    finally:
        if paused:
            try:docker('unpause',d['Id'])
            except BaseException as e:cleanup=e
    if primary and cleanup:
        e=RuntimeError('LAYER_BACKUP_AND_UNPAUSE_FAILED');e.details={'stage':STAGE,'primary_error':safe_error(primary),'cleanup_error':safe_error(cleanup)};raise e
    if primary:raise primary
    if cleanup:raise cleanup
    target.chmod(0o600);need(target.stat().st_size<=268435456,'RUNTIME_ARCHIVE_TOO_LARGE')
    with tarfile.open(target,'r:') as archive:
        members=archive.getmembers();need(len(members)<=2048,'RUNTIME_ARCHIVE_MEMBER_COUNT')
        need(all(not m.name.startswith('/') and '..' not in Path(m.name).parts for m in members),'RUNTIME_ARCHIVE_PATH')
    return {'path':str(target),'sha256':sha(target.read_bytes()),'bytes':target.stat().st_size,'changes':changes}

def build_proxy(before):
    need(sha(before)==SOCKET_HELPER_SHA,'PROXY_ORIGINAL_SHA')
    prefix="import os,sys,stat,socket,subprocess,json\n"
    need(before.decode().startswith(prefix),'PROXY_IMPORT_ANCHOR')
    old=" assert d['Config']['Image']=='directus/directus:12.1.1' and 'DB_DATABASE=av_dec16' in d['Config']['Env']\n assert set(d['NetworkSettings']['Networks'])=={'wo-recovery'} and not d['HostConfig']['PortBindings']\n"
    replacement=" assert 'DB_DATABASE=av_dec16' in d['Config']['Env'] and not d['HostConfig']['PortBindings']\n if not (d['Config']['Image']=='directus/directus:12.1.1' and set(d['NetworkSettings']['Networks'])=={'wo-recovery'}):\n  assert approved_successor(d), 'CMS_APPROVED_SUCCESSOR_REQUIRED'\n"
    # All original fd/host/recovery/privilege/mount/PID/setns/uid-drop guards stay.
    support='''def digest(b):return hashlib.sha256(b).hexdigest()
def trusted(path):
 st=os.lstat(path)
 assert stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022
 with open(path,'rb') as f:return f.read()
def fingerprint(d):
 mounts=sorted((x['Type'],x.get('Name',''),x.get('Source',''),x['Destination'],bool(x['RW']),x.get('Propagation','')) for x in d['Mounts'])
 return digest(json.dumps({'image':d['Image'],'config':d['Config'],'host':d['HostConfig'],'mounts':mounts,'networks':{k:{'aliases':v.get('Aliases'),'priority':v.get('GwPriority',0),'ipam':v.get('IPAMConfig')} for k,v in d['NetworkSettings']['Networks'].items()}},sort_keys=True,separators=(',',':')).encode())
def approved_successor(d):
 path='/srv/recovery/evidence/wo-cms-license-egress.json'
 st=os.stat(path);assert not st.st_mode&0o077
 r=json.loads(trusted(path))
 assert r['format']=='AEROVENTA_CMS_EGRESS_V6' and r['phase'] in ('handover','verifying','accepted')
 assert d['Id']==r['new_id'] and d['Image']==r['snapshot_image'] and fingerprint(d)==r['proxy_candidate_profile']
 assert digest(trusted('/usr/local/sbin/wo-directus'))==r['socket_helper_sha']
 # ProtectHome=yes deliberately hides /root in this private service.
 # Root controller/native guard verify main/native; this helper pins the receipt,
 # exact container profile, visible policy file and effective kernel rules.
 assert digest(trusted('/etc/wo-recovery-v2/web-out.nft'))==r['fw_after_sha']
 assert set(d['NetworkSettings']['Networks'])=={'wo-recovery','wo-web-out'}
 ep=d['NetworkSettings']['Networks']['wo-web-out']
 assert ep['IPAddress']==r['wan_ip'] and ep['MacAddress']==r['wan_mac'] and ep.get('GwPriority')==1
 assert d['Config']['User'] in ('node','1000','1000:1000')
 assert any(m.get('Name')=='wo-cms-vol' and m['Destination']=='/directus/uploads' and m['RW'] for m in d['Mounts'])
 for family,table,marker in [('inet','wo_web_out','av-cms-egress-deny'),('bridge','av_cms_isolation','av-cms-lateral-deny')]:
  raw=subprocess.check_output(['/usr/sbin/nft','-j','list','table',family,table],timeout=8)
  assert any(x.get('rule',{}).get('comment')==marker for x in json.loads(raw)['nftables'])
 return True
'''
    text=before.decode();need(text.count(old)==1 and text.count('def app():')==1,'PROXY_GUARD_ANCHOR')
    text=text.replace(prefix,prefix+'import hashlib\n',1).replace('def app():',support+'def app():',1).replace(old,replacement,1)
    ast.parse(text);return text.encode()

def reset_cms_proxy(s):
    checked(SOCKET_HELPER,s.get('socket_helper_sha',SOCKET_HELPER_SHA))
    # Failed socket is an expected RECOVERY state; never demand active before reset.
    run('/usr/bin/systemctl','stop','wo-directus.service')
    run('/usr/bin/systemctl','reset-failed','wo-directus.service','wo-directus.socket')
    run('/usr/bin/systemctl','start','wo-directus.socket')
    st=Path('/run/wo-directus.sock').lstat()
    need(stat.S_ISSOCK(st.st_mode) and st.st_uid==0 and stat.S_IMODE(st.st_mode)==0o600,'PRIVATE_SOCKET_ACCESS_DRIFT')

def wait_ping():
    first=None
    for n in range(12):
        try:private_ping();return
        except Exception as e:
            if first is None:first=e
            result=run('/usr/bin/systemctl','show','wo-directus.socket','-p','ActiveState','--value').strip()
            if result==b'failed':
                code=run('/usr/bin/systemctl','show','wo-directus.service','-p','ExecMainStatus','--value').decode().strip()
                raise OperationFailure(STAGE,'wo-directus.service','socket-activation',int(code) if code.isdigit() else None) from e
            if n<11:time.sleep(2)
    raise first


def preflight_current(s):
    need(s['format'] in ('AEROVENTA_CMS_EGRESS_V4','AEROVENTA_CMS_EGRESS_V5','AEROVENTA_CMS_EGRESS_V6') and s['phase'] in ('failed','rolled_back'),'RESUME_PHASE_REQUIRED')
    old=inspect(s['old']['Id']);d=inspect(s['new_id'])
    need(old['Name']=='/wo-cms' and old['State']['Running'] and not old['State'].get('Paused') and same_effective_profile(old,s['old']),'CURRENT_ORIGINAL_DRIFT')
    need(not d['State']['Running'] and d['Name']=='/wo-cms-reverted-'+s['tag'],'CURRENT_CANDIDATE_DRIFT')
    image=image_info(s['snapshot_image']);base=image_info(old['Image'])
    need(d['Image']==image['Id'] and image['RootFS']['Layers']==s['snapshot_layers'] and image['RootFS']['Layers'][:len(base['RootFS']['Layers'])]==base['RootFS']['Layers'],'CURRENT_IMAGE_DRIFT')
    compare=copy.deepcopy(old);compare['HostConfig']['RestartPolicy']={'Name':'no','MaximumRetryCount':0}
    validate_payload(compare,{'HostConfig':d['HostConfig'],'Env':d['Config']['Env']},created=True)
    want=payload(old,s['wan_mac'],s['tag'],image['Id'])
    need(d['Config']=={k:v for k,v in want.items() if k not in ('HostConfig','NetworkingConfig')},'CURRENT_CANDIDATE_CONFIG')
    need(d['HostConfig']['Dns']==['8.8.8.8','1.1.1.1'] and d['HostConfig'].get('Binds')==want['HostConfig'].get('Binds'),'CURRENT_DNS_OR_BINDS')
    need(not docker('ps','-aq','--filter','name=^/wo-cms-before-license-'+s['tag']+'$').strip(),'RETAINED_NAME_COLLISION')
    need(mount_list(d)==mount_list(old),'CURRENT_MOUNTS')
    need(set(old['NetworkSettings']['Networks'])=={NET} and set(d['NetworkSettings']['Networks'])=={NET,WAN},'CURRENT_NETWORKS')
    ep=d['NetworkSettings']['Networks'][WAN]
    # Stopped inspect MAC is operational and may be empty on Docker 29.1.3; configured identity is DesiredMacAddress.
    configured_wan_endpoint(d['Id'],ep,s['wan_mac'])
    need(peers()==s['peers'],'CURRENT_OTHER_CONTAINERS_CHANGED')
    for path,name in ((FW,'firewall.before'),(NATIVE,'native.before')):
        need(checked(path)==checked(Path(s['checkpoint'])/name),'CURRENT_BASELINE_FILES')
    checked(MAIN,MAIN_SHA);checked(SOCKET_HELPER,SOCKET_HELPER_SHA)
    need(engine_version()['Version']=='29.1.3','CURRENT_DOCKER_CHANGED')
    return old,d,image

def rollback(s):
    mark('rollback.preflight',s)
    verify_owned_operation_files(s,'rollback')
    if TIMER.exists():
        need(checked(TIMER)==TIMING,'ROLLBACK_TIMER_DRIFT')
        run('/usr/bin/systemctl','disable','--now',TIMER.name)
    d=inspect(s['new_id']);need(d['Image']==s['snapshot_image'],'ROLLBACK_CANDIDATE_IMAGE')
    mark('rollback.candidate_stop',s)
    docker('update','--restart=no',d['Id'])
    if d['State']['Running']:docker('stop','--timeout','20',d['Id'])
    prove_candidate_stopped(d['Id'])
    if inspect(d['Id'])['Name']=='/wo-cms':docker('rename',d['Id'],'wo-cms-reverted-'+s['tag'])
    old=inspect(s['old']['Id'])
    if old['Name']!='/wo-cms':docker('rename',old['Id'],'wo-cms')
    docker('update','--restart='+restart_argument(s['old']['HostConfig']['RestartPolicy']),old['Id'])
    mark('rollback.policy_restore',s)
    prove_candidate_stopped(d['Id'])
    for path,name in ((FW,'firewall.before'),(NATIVE,'native.before')):
        atomic(path,checked(Path(s['checkpoint'])/name),s['modes'][str(path)])
    run('/usr/sbin/nft','-f',str(FW))
    p=subprocess.run(['/usr/sbin/nft','list','table','bridge','av_cms_isolation'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if p.returncode==0:run('/usr/sbin/nft','delete','table','bridge','av_cms_isolation')
    drop_start_guard()
    if s.get('proxy_before'):
        raw=checked(Path(s['proxy_before']),SOCKET_HELPER_SHA)
        need(sha(checked(SOCKET_HELPER)) in (s['socket_helper_sha'],SOCKET_HELPER_SHA),'ROLLBACK_PROXY_DRIFT')
        atomic(SOCKET_HELPER,raw,s['proxy_mode'])
    else:checked(SOCKET_HELPER,SOCKET_HELPER_SHA)
    original_state=inspect(old['Id'])['State']
    if original_state.get('Paused'):
        need(old['Id'] in s.get('pause_attempted',[]),'ROLLBACK_UNEXPECTED_PAUSE');docker('unpause',old['Id'])
    if not original_state['Running']:docker('start',old['Id'])
    mark('rollback.original_backend',s);backend_ping(old['Id'])
    mark('rollback.private_socket',s);reset_cms_proxy({'socket_helper_sha':SOCKET_HELPER_SHA});wait_ping();prove_proxy_namespace(inspect(old['Id']))
    need(same_effective_profile(inspect(old['Id']),s['old']),'ROLLBACK_ORIGINAL_PROFILE')
    need(peers()==s['peers'],'ROLLBACK_PEER_DRIFT')
    for path,data in ((SVC,SERVICE),(TIMER,TIMING),(BOOT,BOOT_TEXT)):
        if path.exists():need(checked(path)==data,'ROLLBACK_OWNED_UNIT_DRIFT');path.unlink()
    run('/usr/bin/systemctl','daemon-reload')
    if 'unit_files' in s:verify_unit_files(s['unit_files'])
    if HELPER.exists():checked(HELPER,s['helper_sha']);HELPER.unlink()
    s['phase']='rolled_back';mark('rollback.complete',s)
    archive_history(s,checked(STATE),'rolled_back')
    print('CMS_EGRESS_ROLLED_BACK previous_container='+old['Id'][:12],flush=True)


def apply(resume=False):
    need(resume,'RESUME_ONLY');mark('recovery.preflight')
    raw=checked(STATE);previous=json.loads(raw)
    need(previous.get('format') in ('AEROVENTA_CMS_EGRESS_V4','AEROVENTA_CMS_EGRESS_V5','AEROVENTA_CMS_EGRESS_V6') and previous.get('phase') in ('failed','rolled_back'),'RESUME_PHASE_REQUIRED')
    prior_point=Path(previous['checkpoint'])
    need(prior_point.resolve()==prior_point and prior_point.parent==BASE,'PRIOR_CHECKPOINT_SCOPE')
    checked(prior_point/'maintenance.py',previous['helper_sha'])
    checked(Path('/etc/systemd/system/wo-directus.service'),'0de0108ac52ed70dcd4718e6ea861584160cb7588194ce4c18ec20cd1c5ccb16')
    checked(Path('/etc/systemd/system/wo-directus.socket'),'8f95735e5a01a5318cf0f7087c76781598e0e624b78a37494a4948fed3530394')
    daemon_before=daemon_identity()
    previous['original_error']=previous.get('original_error') or {'stage':'private_proxy.activation','type':'AssertionError','unit':'wo-directus.service','returncode':1,'source_line':8,'utc':'2026-12-31T17:33:28Z','evidence':'Owner primary journal; literal image predicate'}
    try:recover_original_access(previous,raw)
    except BaseException as e:
        previous['phase']='failed';previous['rollback_error']=safe_error(e);record(previous)
        print(json.dumps({'state':'CMS_ORIGINAL_ACCESS_RECOVERY_FAILED','original_error':previous['original_error'],'rollback_error':previous['rollback_error']}),flush=True);raise
    need(daemon_identity()==daemon_before,'DOCKER_DAEMON_CHANGED_DURING_RECOVERY')
    previous=json.loads(checked(STATE))
    try:
        mark('preflight.candidate_handover')
        old,d,image=preflight_current(previous)
    except BaseException as e:
        print(json.dumps({'state':'CMS_ORIGINAL_PRIVATE_ACCESS_RESTORED_HANDOVER_BLOCKED','guard':str(e) if isinstance(e,RuntimeError) else type(e).__name__,'original_private_access_recovered':True}),flush=True)
        raise
    before_proxy=checked(SOCKET_HELPER,SOCKET_HELPER_SHA);new_proxy=build_proxy(before_proxy)
    before_fw=checked(FW,FW_SHA);before_native=checked(NATIVE,NATIVE_SHA)
    wan_peers=wan_identities()
    new_fw=firewall(before_fw.decode(),previous['wan_mac']).encode()
    start_fw=start_guard(previous['wan_mac'],wan_peers).encode()
    new_native=native_patch(before_native.decode()).encode()
    run('/usr/sbin/nft','-c','-f','-',data=new_fw);run('/usr/sbin/nft','-c','-f','-',data=start_fw)
    unit_files=unit_preflight()
    mark('preflight.resumed_artifacts')
    old=inspect('wo-cms');d=inspect(previous['new_id'])
    compare=copy.deepcopy(old);compare['HostConfig']['RestartPolicy']={'Name':'no','MaximumRetryCount':0}
    validate_payload(compare,{'HostConfig':d['HostConfig'],'Env':d['Config']['Env']},created=True)
    need(mount_list(old)==mount_list(d),'RETAINED_MOUNTS')
    unit_files=unit_preflight();caps=read_caps(old['Id']);maps=read_id_maps(old)
    need(int(caps['CapBnd'],16)&~CAP_MASK==0 and caps['NoNewPrivs']=='1' and caps['Seccomp']=='2','RETAINED_EFFECTIVE_ISOLATION')
    version=engine_version();need(version['Version']=='29.1.3' and version['ApiVersion']=='1.52','AUDITED_PLATFORM_CHANGED')
    peer_state=peers();wan=json.loads(docker('network','inspect',WAN))[0]
    need({v['Name'] for v in wan['Containers'].values()}==PEERS and not wan['Internal'] and not wan.get('EnableIPv6'),'RETAINED_WAN_PEERS')
    need(wan['IPAM']['Config'][0]['Subnet']=='172.19.0.0/16' and wan['Options']['com.docker.network.bridge.name']==BRIDGE,'RETAINED_WAN_PROFILE')
    need(all(v['IPv4Address'].split('/')[0]!=IP for v in wan['Containers'].values()),'RETAINED_IP_OCCUPIED')
    resolved=addresses()
    point=Path(tempfile.mkdtemp(prefix='av-cms-license-v6-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-',dir=BASE));point.chmod(0o700)
    s={'format':'AEROVENTA_CMS_EGRESS_V6','phase':'preparing','checkpoint':str(point),'tag':previous['tag'],'old':old,'new_id':d['Id'],'snapshot_image':image['Id'],'snapshot_layers':image['RootFS']['Layers'],'main_sha':MAIN_SHA,'native_after_sha':sha(new_native),'fw_after_sha':sha(new_fw),'helper_sha':sha(Path(__file__).read_bytes()),'socket_helper_sha':sha(new_proxy),'proxy_before':str(point/'proxy.before'),'proxy_mode':stat.S_IMODE(SOCKET_HELPER.stat().st_mode),'boot_sha':sha(BOOT_TEXT),'wan_ip':IP,'wan_mac':previous['wan_mac'],'caps_status':caps,'id_maps':maps,'unit_files':unit_files,'docker_runtime':daemon_before,'docker_version':version,'peers':peer_state,'configuration_started':False,'previous_operation':preserve_receipt({'data':previous,'raw':checked(STATE)}),'modes':{str(p):stat.S_IMODE(p.stat().st_mode) for p in (FW,NATIVE)}}
    for name,data in (('firewall.before',before_fw),('native.before',before_native),('main.before',checked(MAIN,MAIN_SHA)),('proxy.before',before_proxy),('proxy.after',new_proxy),('firewall.after',new_fw),('native.after',new_native),('maintenance.py',Path(__file__).read_bytes()),('container.before.json',json.dumps(old).encode()),('candidate.before.json',json.dumps(d).encode())):atomic(point/name,data)
    record(s)
    try:
        s['pause_attempted']=[old['Id']];mark('backup.current_layers',s)
        s['runtime_layers']={'original':runtime_layer(old,point,'original'),'candidate':runtime_layer(d,point,'candidate')};record(s)
        print('BACKUP_VERIFIED '+str(point),flush=True)
        for name,a,b in (('proxy',before_proxy,new_proxy),('native',before_native,new_native),('firewall',before_fw,new_fw)):
            print(''.join(difflib.unified_diff(a.decode().splitlines(True),b.decode().splitlines(True),fromfile=name+':before',tofile=name+':after')),flush=True)
        print('ROLLBACK_COMMAND python3 -I -B '+shlex.quote(str(point/'maintenance.py'))+' rollback',flush=True)
        verify_unit_files(unit_files);need(peers()==peer_state,'PREWRITE_PEER_DRIFT')
        s['configuration_started']=True;mark('install.firewall_dependency',s)
        BOOT.parent.mkdir(mode=0o755,exist_ok=True);atomic(BOOT,BOOT_TEXT,0o644)
        run('/usr/bin/systemctl','daemon-reload');verify_units(s)
        mark('install.cms_isolation',s);atomic(FW,new_fw,s['modes'][str(FW)]);run('/usr/sbin/nft','-f',str(FW))
        run('/usr/sbin/nft','-f','-',data=('add element inet wo_web_out av_cms_license_v4 { '+', '.join(x+' timeout 5m' for x in resolved)+' }\n').encode())
        run('/usr/sbin/nft','-f','-',data=start_fw);prove_start_policy(s['wan_mac'],wan_peers)
        atomic(NATIVE,new_native,s['modes'][str(NATIVE)]);atomic(SOCKET_HELPER,new_proxy,s['proxy_mode'])
        atomic(HELPER,Path(__file__).read_bytes());atomic(SVC,SERVICE,0o644);atomic(TIMER,TIMING,0o644)
        mark('switch.restart_policy',s);docker('update','--restart='+restart_argument(old['HostConfig']['RestartPolicy']),d['Id'])
        live_candidate=inspect(d['Id']);validate_payload(old,{'HostConfig':live_candidate['HostConfig'],'Env':live_candidate['Config']['Env']},created=True)
        configured_wan_endpoint(d['Id'],live_candidate['NetworkSettings']['Networks'][WAN],s['wan_mac'])
        mark('switch.original_stop',s);docker('update','--restart=no',old['Id']);docker('stop','--timeout','20',old['Id'])
        docker('rename',old['Id'],'wo-cms-before-license-'+s['tag']);docker('rename',d['Id'],'wo-cms')
        mark('switch.candidate_start',s);docker('start',d['Id'])
        started=inspect(d['Id']);need(started['State']['Running'] and set(started['NetworkSettings']['Networks'])=={NET,WAN},'CANDIDATE_START_NETWORKS')
        runtime_wan_endpoint(started['NetworkSettings']['Networks'][WAN],s['wan_mac'])
        need(peers()==peer_state,'POSTSTART_PEER_DRIFT')
        prove_start_policy(s['wan_mac'],wan_peers)
        drop_start_guard();prove_permanent_policy(s['wan_mac'])
        backend_ping(d['Id'])
        s['proxy_candidate_profile']=profile(inspect('wo-cms'));s['profile_hash']=s['proxy_candidate_profile'];s['phase']='handover';mark('switch.private_namespace',s)
        reset_cms_proxy(s);wait_ping();prove_proxy_namespace(inspect('wo-cms'))
        s['phase']='verifying';mark('verify.network_and_identity',s);verify(s,probes=True)
        mark('install.refresh_timer',s)
        run('/usr/bin/systemctl','daemon-reload');run('/usr/bin/systemctl','enable','--now',TIMER.name)
        s['refresh_proof']=refresh_restricted();record(s);verify(s)
        s['phase']='accepted';mark('ready.owner_oig',s)
        print(json.dumps({'state':'CMS_LICENSE_EGRESS_READY_OWNER_ACTIVATION_PENDING','checkpoint':str(point),'existing_candidate_reused':True,'new_containers':0,'new_images':0,'original_private_access_recovered':True,'current_layers_backed_up':True,'proxy_guards_exact_successor_only':True,'adjacent_services_unchanged':True,'license_key_read':False,'reader_restored':False}),flush=True)
    except BaseException as original:
        finish_failure(s,original)
        raise original


def finish_failure(s,original):
    s['phase']='failed';s['original_error']=safe_error(original);record(s)
    try:rollback(s)
    except BaseException as rollback_error:
        s['phase']='failed';s['rollback_error']=safe_error(rollback_error);record(s)
    print(json.dumps({'state':'CMS_OPERATION_FAILED','original_error':s['original_error'],'rollback_error':s.get('rollback_error'),'checkpoint':s['checkpoint']}),flush=True)


def main():
    need(sys.flags.isolated and os.geteuid()==0 and socket.gethostname().split('.')[0]=='yaygbkjqsl','WRONG_ROOT_HOST_OR_PYTHON_MODE')
    import resource
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    os.umask(0o077)
    os.environ.clear();os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',LC_ALL='C')
    need(len(sys.argv)==2 and sys.argv[1] in ('resume','refresh','rollback'),'MODE')
    if sys.argv[1]=='refresh':refresh();return
    with open('/run/wo-bridge-maint.lock','a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if sys.argv[1]=='resume':apply(resume=True)
        else:
            s=load();need(sha(Path(__file__).read_bytes())==s['helper_sha'],'ROLLBACK_HELPER_DRIFT');rollback(s)
if __name__=='__main__':
    try:main()
    except Exception as e:
        # Never emit command stderr, container configuration or HTTP bodies.
        print('STOP '+str(e) if isinstance(e,RuntimeError) else 'STOP '+type(e).__name__,file=sys.stderr);sys.exit(1)
