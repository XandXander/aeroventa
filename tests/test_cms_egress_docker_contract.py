"""Real existing CI Docker API/CLI contract; no container process is ever started.
No VPS, registry pull, key, license endpoint or application service is used.
"""
import importlib.util, io, ipaddress, json, os, tarfile, tempfile
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'scripts/admin/pr12-cms-license-egress.py'
spec=importlib.util.spec_from_file_location('cms_contract',P);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
tag='av-cms-contract-'+str(os.getpid());containers=[];networks=[];volumes=[];images=[]
def directory(a,path,uid=1000):
    t=tarfile.TarInfo(path);t.type=tarfile.DIRTYPE;t.mode=0o755;t.uid=t.gid=uid;a.addfile(t)
def tar_bytes(file_content=None):
    stream=io.BytesIO()
    with tarfile.open(fileobj=stream,mode='w') as a:
        if file_content is None:
            for path in ['directus','directus/uploads','home','home/node','home/node/.pm2']:directory(a,path)
        else:
            t=tarfile.TarInfo('home/node/.pm2/module_conf.json');t.mode=0o644;t.uid=t.gid=1000;t.size=len(file_content);a.addfile(t,io.BytesIO(file_content))
    return stream.getvalue()
try:
    version=m.engine_version();print('ACTUAL_CI_DOCKER '+json.dumps(version))
    image=m.extracted_image_id(m.docker('image','import','-',data=tar_bytes()).decode());images.append(image)
    m.NET=tag+'-private';m.WAN=tag+'-wan'
    m.docker('network','create','--internal',m.NET);networks.append(m.NET)
    m.docker('network','create',m.WAN);networks.append(m.WAN)
    wan=json.loads(m.docker('network','inspect',m.WAN))[0]
    subnet=ipaddress.ip_network(wan['IPAM']['Config'][0]['Subnet']);m.IP=str(subnet.broadcast_address-1)
    volume=tag+'-uploads';m.docker('volume','create',volume);volumes.append(volume)
    args=['create','--name',tag+'-original','--user','1000:1000','--network',m.NET,'--cap-drop','ALL','--dns','127.0.0.1','--security-opt','no-new-privileges:true','--restart','unless-stopped','--env','PUBLIC_URL=http://wo-cms:8055','--env','TELEMETRY=false','--volume',volume+':/directus/uploads:rw,z']
    for cap in sorted(m.CAPS):args.extend(['--cap-add',cap])
    args.extend([image,'/never-started'])
    original_id=m.docker(*args).decode().strip();containers.append(original_id)
    data=b'{"retained":"actual Docker writable layer"}\n'
    m.docker('cp','--archive','-',original_id+':/',data=tar_bytes(data))
    original=m.inspect(original_id)
    with tempfile.TemporaryDirectory() as td:
        m.STATE=Path(td)/'receipt.json'
        op={'phase':'preparing','old':original}
        m.snapshot_current(op);images.append(op['fresh_snapshot_image'])
        snapshot=op['snapshot_image']
        # This runs the REAL Engine /containers/create request with both endpoint
        # settings, original HostConfig and preserved volume/capabilities.
        candidate_id=m.create(tag+'-candidate',m.payload(original,'02:ae:01:02:03:04',tag,snapshot));containers.append(candidate_id)
        candidate=m.inspect(candidate_id)
        m.validate_payload(original,{'HostConfig':candidate['HostConfig'],'Env':candidate['Config']['Env']},created=True)
        assert m.mount_list(candidate)==m.mount_list(original)
        assert candidate['Image']==snapshot and set(candidate['NetworkSettings']['Networks'])=={m.NET,m.WAN}
        op['new_id']=candidate_id;op['layer_inventory']={'pids_empty':True,'files':[{'path':'/home/node/.pm2/module_conf.json','sha':m.sha(data),'size':len(data),'uid':1000,'gid':1000,'mode':0o644}]}
        m.verify_layer_files(op)
        second={'phase':'preparing','old':original}
        m.snapshot_current(second,{'snapshot_image':snapshot});images.append(second['fresh_snapshot_image'])
        assert second['snapshot_reused'] and second['snapshot_image']==snapshot
        for cid in containers:assert not m.inspect(cid)['State']['Running']
        print('REAL_DOCKER_CONTRACT_PASS default-paused commit, parsed+inspected image ID, full-layer reuse, actual Engine create, preserved caps/mounts, stopped-container archive metadata; no container started')
finally:
    for cid in reversed(containers):m.docker('rm',cid)
    for network in reversed(networks):m.docker('network','rm',network)
    for volume in reversed(volumes):m.docker('volume','rm',volume)
    for image in dict.fromkeys(reversed(images)):m.docker('image','rm','--no-prune',image)
