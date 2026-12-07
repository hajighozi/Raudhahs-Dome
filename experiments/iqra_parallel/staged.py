"""Resumable single-worker execution. Run each role separately."""
import argparse, hashlib, json, os, pathlib, subprocess, sys, time, uuid

ROLES = ('flora', 'fauna', 'forge')
RUNNER = pathlib.Path(__file__).with_name('runner.py')

def sha(data):
    return hashlib.sha256(data).hexdigest()

def read_valid(path, role, mode, fingerprint, run_id):
    try:
        r = json.loads(path.read_text())
        w = r['worker']
        if (r['run_id'], r['fingerprint'], w['role'], w['mode']) == (run_id, fingerprint, role, mode) and w['output'].strip() and w['sha256'] == sha(w['output'].encode()):
            return r
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--state', required=True, type=pathlib.Path)
    p.add_argument('--mode', required=True, choices=('fixture', 'live'))
    p.add_argument('--role', required=True, choices=(*ROLES, 'merge'))
    p.add_argument('--fault', default='', choices=('', *ROLES))
    p.add_argument('--timeout', type=float, default=90)
    a = p.parse_args()
    if a.timeout <= 0:
        p.error('timeout must be positive')
    a.state.mkdir(parents=True, exist_ok=True)
    run_id = str(a.state.resolve())
    fingerprint = sha(RUNNER.read_bytes() + pathlib.Path(__file__).read_bytes() + a.mode.encode() + os.environ.get('OPENAI_MODEL', '').encode())
    def path(role):
        return a.state / (role + '.json')
    def valid(role):
        return read_valid(path(role), role, a.mode, fingerprint, run_id)
    if a.role == 'merge':
        receipts = {r: valid(r) for r in ROLES}
        missing = [r for r, v in receipts.items() if v is None]
        print(json.dumps({'status': 'BLOCKED' if missing else ('FIXTURE_PASS' if a.mode == 'fixture' else 'LIVE_PENDING_REVIEW'), 'missing': missing, 'receipts': receipts, 'parallel_verified': False, 'auto_publish': False}))
        return int(bool(missing))
    if valid(a.role):
        print(json.dumps({'status': 'REUSED', 'role': a.role}))
        return 0
    if a.mode == 'live' and not all(os.environ.get(k) for k in ('OPENAI_API_KEY', 'OPENAI_MODEL')):
        print(json.dumps({'status': 'BLOCKED', 'reason': 'missing live configuration'}))
        return 1
    tmp = a.state / (a.role + '.' + uuid.uuid4().hex + '.tmp')
    try:
        proc = subprocess.run([sys.executable, str(RUNNER), '--mode', a.mode, '--worker', a.role, '--fault', a.fault], capture_output=True, text=True, timeout=a.timeout, check=True)
        w = json.loads(proc.stdout)
        record = {'run_id': run_id, 'fingerprint': fingerprint, 'worker': w, 'saved_at': time.time()}
        tmp.write_text(json.dumps(record, ensure_ascii=False))
        if not read_valid(tmp, a.role, a.mode, fingerprint, run_id):
            raise ValueError('invalid receipt')
        os.replace(tmp, path(a.role))
        print(json.dumps({'status': 'SAVED', 'role': a.role}))
        return 0
    except (subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError) as e:
        print(json.dumps({'status': 'BLOCKED', 'role': a.role, 'reason': type(e).__name__}))
        return 1
    finally:
        tmp.unlink(missing_ok=True)

if __name__ == '__main__':
    sys.exit(main())
