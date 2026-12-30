#!/usr/bin/env python3
"""Owner-run, hash-guarded CMS route edit. No generator/certificate/service writes."""
import copy
import datetime
import difflib
import fcntl
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import shlex
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import time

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
    raw = subprocess.check_output(['docker', '--host', 'unix:///var/run/docker.sock', 'inspect', 'wo-traefik-int'], timeout=20)
    c = json.loads(raw)[0]
    require(c['Name'] == '/wo-traefik-int' and c['State']['Running'], 'Expected routing container unavailable')
    ports = [int(p.split('/')[0]) for p, bs in c['NetworkSettings']['Ports'].items()
             if p.endswith('/tcp') and any(str(b.get('HostPort')) == '443' for b in (bs or []))]
    require(len(ports) == 1, 'Ambiguous native HTTPS port; nothing guessed')
    networks = c['NetworkSettings']['Networks']
    addresses = [n['IPAddress'] for _, n in sorted(networks.items()) if n.get('IPAddress')]
    require(addresses and ipaddress.ip_address(addresses[0]).is_private, 'No native private routing address')
    return {'id': c['Id'], 'started_at': c['State']['StartedAt'], 'ip': addresses[0], 'port': ports[0]}


def probe(rt, path):
    # Native private bridge only: no VPS public-IP hairpin, DNS or TLS bypass.
    context = ssl.create_default_context()
    with context.wrap_socket(socket.create_connection((rt['ip'], rt['port']), timeout=5), server_hostname=HOST) as s:
        certificate = sha(s.getpeercert(binary_form=True))
        s.sendall(('GET ' + path + ' HTTP/1.1\r\nHost: ' + HOST + '\r\nConnection: close\r\n\r\n').encode())
        response = http.client.HTTPResponse(s)
        response.begin()
        return response.status, certificate


def verify_view(rt, expanded, certificate, wait=False):
    expected = {'/policies': 403 if expanded else 404, '/users/me': 403, '/admin': 404}
    if expanded:
        expected.update({p: 403 for p in ROOTS + IDS})
    deadline = time.monotonic() + (15 if wait else 0)
    while True:
        statuses = {}
        for path, status in expected.items():
            actual, peer = probe(rt, path)
            require(peer == certificate, 'TLS peer changed; do not touch certificates')
            statuses[path] = actual
        if statuses == expected:
            return statuses
        if not wait or time.monotonic() >= deadline:
            raise RuntimeError('CMS routing/IP-guard view mismatch: ' + json.dumps(statuses))
        time.sleep(1)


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
            atomic(before_raw, receipt['metadata'])
            statuses = verify_view(rt, False, receipt['certificate_sha256'], wait=True)
            protected_files()
            require(sha(CFG.read_bytes()) == OLD_SHA, 'Rollback hash mismatch')
            print(json.dumps({'state': 'CMS_ROUTE_ROLLED_BACK', 'statuses': statuses, 'generator_unchanged': True, 'reader_acceptance': 'NOT_CLAIMED'})); return
        require(len(sys.argv) == 2, 'Unexpected apply arguments')
        before_raw = CFG.read_bytes()
        before, after, after_raw = candidate(before_raw)
        status, certificate = probe(rt, '/users/me')
        require(status == 403, 'Native source-IP guard baseline not confirmed; no write')
        verify_view(rt, False, certificate)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        point = Path(tempfile.mkdtemp(prefix='av-build4-cms-route-' + stamp + '-', dir=EVIDENCE))
        os.chmod(point, 0o700)
        private_write(point / 'cms.before.json', before_raw)
        private_write(point / 'generator.before', GEN.read_bytes())
        private_write(point / 'cms.after.json', after_raw)
        metadata = {'uid': s.st_uid, 'gid': s.st_gid, 'mode': stat.S_IMODE(s.st_mode)}
        receipt = {'format': 'AEROVENTA_CMS_EDGE_ONLY_V1', 'before_sha256': OLD_SHA, 'after_sha256': sha(after_raw), 'generator_sha256': GEN_SHA, 'unit_sha256': UNIT_SHA, 'metadata': metadata, 'runtime': rt, 'certificate_sha256': certificate, 'reader_acceptance': 'PENDING_BEGET_AUTHENTICATED_CHECK'}
        private_write(point / 'receipt.json', (json.dumps(receipt, indent=2) + '\n').encode())
        diff = '\n'.join(difflib.unified_diff(json.dumps(before, indent=2).splitlines(), json.dumps(after, indent=2).splitlines(), fromfile=str(CFG) + ':before', tofile=str(CFG) + ':after', lineterm=''))
        private_write(point / 'cms.diff', (diff + '\n').encode())
        print('BACKUP_VERIFIED ' + str(point), flush=True)
        print(diff, flush=True)
        print('GENERATOR_UNCHANGED ' + GEN_SHA, flush=True)
        rollback = 'python3 -I -B ' + shlex.quote(str(Path(__file__).resolve())) + ' rollback ' + shlex.quote(str(point))
        print('ROLLBACK_COMMAND ' + rollback, flush=True)
        require(CFG.read_bytes() == before_raw, 'CMS changed during preparation; no write')
        protected_files()
        try:
            atomic(after_raw, metadata)
            statuses = verify_view(rt, True, certificate, wait=True)
            protected_files()
            now = runtime()
            require(now['id'] == rt['id'] and now['started_at'] == rt['started_at'], 'Unexpected routing restart')
            require(CFG.read_bytes() == after_raw, 'Post-write CMS hash drift')
            current = CFG.stat()
            require((current.st_uid, current.st_gid, stat.S_IMODE(current.st_mode)) == (s.st_uid, s.st_gid, 0o444), 'CMS metadata drift')
            print(json.dumps({'state': 'CMS_ROUTE_APPLIED', 'checkpoint': str(point), 'after_sha256': sha(after_raw), 'statuses_from_disallowed_private_source': statuses, 'generator_unchanged': True, 'unit_unchanged': True, 'container_not_restarted': True, 'reader_acceptance': 'PENDING_BEGET_AUTHENTICATED_CHECK', 'rollback_command': rollback}), flush=True)
        except BaseException:
            require(CFG.read_bytes() in (before_raw, after_raw), 'External CMS drift; automatic overwrite refused; use checkpoint')
            atomic(before_raw, metadata)
            verify_view(rt, False, certificate, wait=True)
            require(sha(CFG.read_bytes()) == OLD_SHA, 'Automatic rollback hash mismatch')
            print('CMS_ROUTE_AUTOMATICALLY_ROLLED_BACK ' + str(point), flush=True)
            raise


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('STOP ' + str(error), file=sys.stderr)
        sys.exit(1)
