#!/usr/bin/env python3
"""Owner-run, hash-guarded CMS route edit. No generator/certificate/service writes."""
import copy
import datetime
import difflib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shlex
import socket
import stat
import subprocess
import sys
import tempfile

CFG = Path('/etc/wo-recovery-v2/traefik.d/wo-cms-edge.yml')
GEN = Path('/usr/local/sbin/wo-cms-edge-renew')
UNIT = Path('/etc/systemd/system/wo-cms-edge-renew.service')
EVIDENCE = Path('/srv/recovery/evidence')
OLD_SHA = '08826c208e1b0c92470b4ce67d041f350415f193ab18f93bd9ed80d23380c1c4'
GEN_SHA = '97e4c564f1f96eb7baec0172b7709db7c8e4b3ebfa9d68314a1a417250765738'
UNIT_SHA = '5bb8f7ad486f8c838d53d0acffa0d3ac40c4dd03a43315fcc22d17ad3c6cdfe6'
HOST = 'cms.aeroventa.ru'
ROOTS = ('/policies', '/roles', '/permissions', '/users')
IDS = ('/users/d2d63b18-4032-4ca9-aab5-581fdd1e7601',
       '/roles/d2d63b18-4032-4ca9-aab5-581fdd1e7602',
       '/policies/d2d63b18-4032-4ca9-aab5-581fdd1e7603')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def protected_files():
    for path, expected in ((GEN, GEN_SHA), (UNIT, UNIT_SHA)):
        s = path.lstat()
        require(stat.S_ISREG(s.st_mode) and s.st_uid == 0, 'Protected file ownership/type drift: ' + str(path))
        require(sha(path.read_bytes()) == expected, 'Protected file hash drift: ' + str(path))


def candidate(raw):
    require(sha(raw) == OLD_SHA, 'CMS config differs from Owner readback; no automatic rebase')
    before = json.loads(raw)
    router = before['http']['routers']['avCmsEditorApi']
    require(router['entryPoints'] == ['public443'] and router['service'] == 'avCmsEditorBackend', 'CMS router drift')
    require(router['middlewares'] == ['avCmsHostingOnly'] and router['tls'] == {}, 'CMS auth/TLS binding drift')
    require(before['http']['middlewares']['avCmsHostingOnly']['ipAllowList']['sourceRange'] == ['185.225.33.176/32'], 'IP guard drift')
    rule = router['rule']
    require(rule.startswith('Host(`cms.aeroventa.ru`) && (') and rule.endswith(')'), 'Unexpected rule grammar')
    paths = lambda values: '(' + ' || '.join('Path(`' + p + '`)' for p in values) + ')'
    root = '((Method(`GET`) || Method(`POST`)) && ' + paths(ROOTS) + ')'
    single = '((Method(`GET`) || Method(`DELETE`)) && ' + paths(IDS) + ')'
    after = copy.deepcopy(before)
    after['http']['routers']['avCmsEditorApi']['rule'] = rule[:-1] + ' || ' + root + ' || ' + single + ')'
    outside = copy.deepcopy(after)
    outside['http']['routers']['avCmsEditorApi']['rule'] = rule
    require(outside == before, 'Non-CMS-rule change refused')
    return before, after, json.dumps(after, separators=(',', ':'), ensure_ascii=False).encode()


def runtime():
    # Read the existing mount through the running process. No host/private-IP
    # connection, self-hairpin, namespace entry, firewall change or docker exec.
    raw = subprocess.check_output(['docker', '--host', 'unix:///var/run/docker.sock', 'inspect', 'wo-traefik-int'], timeout=20)
    c = json.loads(raw)[0]
    require(c['Name'] == '/wo-traefik-int' and c['State']['Running'], 'Expected routing container unavailable')
    pid = int(c['State']['Pid'])
    require(pid > 1, 'Missing routing process')
    mounts = []
    for m in c['Mounts']:
        source = Path(m.get('Source', '/nonexistent'))
        if source == CFG or (source in CFG.parents and source != Path('/')):
            mounts.append((source, m))
    require(mounts, 'CMS native mount not found; no write')
    source, mount = max(mounts, key=lambda item: len(item[0].parts))
    require(source.is_dir() and source != CFG, 'Single-file bind cannot safely reload atomic replacement; no write')
    target = Path(mount['Destination']) / CFG.relative_to(source)
    require(target.is_absolute() and '..' not in target.parts, 'Unexpected CMS mount target')
    visible = Path('/proc') / str(pid) / 'root' / str(target).lstrip('/')
    require(visible.is_file(), 'CMS config not visible to routing process')
    return {'id': c['Id'], 'started_at': c['State']['StartedAt'],
            'pid': pid, 'visible_file': str(visible), 'mount_source': str(source),
            'mount_target': mount['Destination']}


def verify_file(rt, expected):
    require(Path(rt['visible_file']).read_bytes() == expected, 'Container-visible CMS file differs; no HTTP acceptance claimed')
    require(runtime() == rt, 'Routing process or mount changed; review required')


def atomic(data, metadata):
    fd, name = tempfile.mkstemp(prefix='.av-build4-', suffix='.tmp', dir=CFG.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.fchown(f.fileno(), metadata['uid'], metadata['gid'])
            os.fchmod(f.fileno(), metadata['mode'])
        os.replace(name, CFG)
        directory = os.open(CFG.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def private_write(path, data):
    with path.open('xb') as f:
        os.chmod(path, 0o600)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    require(path.read_bytes() == data, 'Backup/receipt readback mismatch')


def main():
    require(os.geteuid() == 0 and socket.gethostname().split('.')[0] == 'yaygbkjqsl', 'Wrong host or not existing root session')
    os.umask(0o077)
    require(len(sys.argv) >= 2 and sys.argv[1] in ('apply', 'rollback'), 'Use apply OR rollback CHECKPOINT')
    with open('/run/wo-bridge-maint.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        protected_files()
        s = CFG.lstat()
        require(stat.S_ISREG(s.st_mode) and s.st_uid == 0 and stat.S_IMODE(s.st_mode) == 0o444, 'CMS file type/owner/mode drift')
        rt = runtime()
        if sys.argv[1] == 'rollback':
            require(len(sys.argv) == 3, 'Exact checkpoint directory required')
            point = Path(sys.argv[2]).resolve()
            require(point.parent == EVIDENCE and point.name.startswith('av-build4-cms-route-') and point.stat().st_uid == 0, 'Unexpected checkpoint')
            receipt = json.loads((point / 'receipt.json').read_text())
            before_raw = (point / 'cms.before.json').read_bytes()
            _, _, after_raw = candidate(before_raw)
            require(sha((point / 'generator.before').read_bytes()) == GEN_SHA, 'Generator backup hash mismatch')
            require(receipt['after_sha256'] == sha(after_raw), 'Receipt/candidate mismatch')
            if CFG.read_bytes() == before_raw:
                print('CMS_ROUTE_ALREADY_ROLLED_BACK'); return
            require(CFG.read_bytes() == after_raw, 'CMS changed after patch; blind rollback refused')
            require(rt['id'] == receipt['runtime']['id'] and rt['started_at'] == receipt['runtime']['started_at'], 'Routing process changed; review required')
            require(sha(Path(__file__).read_bytes()) == receipt['maintenance_sha256'], 'Maintenance copy hash drift')
            atomic(before_raw, receipt['metadata'])
            verify_file(rt, before_raw)
            protected_files()
            require(sha(CFG.read_bytes()) == OLD_SHA, 'Rollback hash mismatch')
            print(json.dumps({'state': 'CMS_ROUTE_ROLLED_BACK', 'container_visible_sha256': OLD_SHA, 'http_acceptance': 'PENDING_BEGET_READBACK', 'generator_unchanged': True, 'reader_acceptance': 'NOT_CLAIMED'})); return
        require(len(sys.argv) == 2, 'Unexpected apply arguments')
        before_raw = CFG.read_bytes()
        before, after, after_raw = candidate(before_raw)
        verify_file(rt, before_raw)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        point = Path(tempfile.mkdtemp(prefix='av-build4-cms-route-' + stamp + '-', dir=EVIDENCE))
        os.chmod(point, 0o700)
        private_write(point / 'cms.before.json', before_raw)
        private_write(point / 'generator.before', GEN.read_bytes())
        private_write(point / 'cms.after.json', after_raw)
        maintenance = Path(__file__).read_bytes()
        private_write(point / 'maintenance.py', maintenance)
        metadata = {'uid': s.st_uid, 'gid': s.st_gid, 'mode': stat.S_IMODE(s.st_mode)}
        receipt = {'format': 'AEROVENTA_CMS_EDGE_ONLY_V2', 'before_sha256': OLD_SHA, 'after_sha256': sha(after_raw), 'generator_sha256': GEN_SHA, 'unit_sha256': UNIT_SHA, 'metadata': metadata, 'runtime': rt, 'maintenance_sha256': sha(maintenance), 'http_acceptance': 'PENDING_BEGET_READBACK', 'reader_acceptance': 'PENDING_BEGET_AUTHENTICATED_CHECK'}
        private_write(point / 'receipt.json', (json.dumps(receipt, indent=2) + '\n').encode())
        diff = '\n'.join(difflib.unified_diff(json.dumps(before, indent=2).splitlines(), json.dumps(after, indent=2).splitlines(), fromfile=str(CFG) + ':before', tofile=str(CFG) + ':after', lineterm=''))
        private_write(point / 'cms.diff', (diff + '\n').encode())
        print('BACKUP_VERIFIED ' + str(point), flush=True)
        print(diff, flush=True)
        print('GENERATOR_UNCHANGED ' + GEN_SHA, flush=True)
        rollback = 'python3 -I -B ' + shlex.quote(str(point / 'maintenance.py')) + ' rollback ' + shlex.quote(str(point))
        print('ROLLBACK_COMMAND ' + rollback, flush=True)
        require(CFG.read_bytes() == before_raw, 'CMS changed during preparation; no write')
        protected_files()
        try:
            atomic(after_raw, metadata)
            verify_file(rt, after_raw)
            protected_files()
            now = runtime()
            require(now['id'] == rt['id'] and now['started_at'] == rt['started_at'], 'Unexpected routing restart')
            require(CFG.read_bytes() == after_raw, 'Post-write CMS hash drift')
            current = CFG.stat()
            require((current.st_uid, current.st_gid, stat.S_IMODE(current.st_mode)) == (s.st_uid, s.st_gid, 0o444), 'CMS metadata drift')
            print(json.dumps({'state': 'CMS_ROUTE_WRITTEN_PENDING_BEGET_READBACK', 'checkpoint': str(point), 'after_sha256': sha(after_raw), 'container_visible_sha256': sha(after_raw), 'http_acceptance': 'PENDING_BEGET_READBACK', 'generator_unchanged': True, 'unit_unchanged': True, 'container_not_restarted': True, 'reader_acceptance': 'PENDING_BEGET_AUTHENTICATED_CHECK', 'rollback_command': rollback}), flush=True)
        except BaseException:
            require(CFG.read_bytes() in (before_raw, after_raw), 'External CMS drift; automatic overwrite refused; use checkpoint')
            atomic(before_raw, metadata)
            verify_file(rt, before_raw)
            require(sha(CFG.read_bytes()) == OLD_SHA, 'Automatic rollback hash mismatch')
            print('CMS_ROUTE_AUTOMATICALLY_ROLLED_BACK ' + str(point), flush=True)
            raise


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('STOP ' + str(error), file=sys.stderr)
        sys.exit(1)
