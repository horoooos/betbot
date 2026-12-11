"""Bound runner storage and publish actual cycle health. No service credentials."""
import argparse,json,os,shutil,subprocess,tempfile
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def git(repo,*args):
    return subprocess.check_output(['git',*args],cwd=repo,timeout=180,text=True).strip()

def size(path):
    if not path.exists():return 0
    return sum(p.stat().st_size for p in path.rglob('*') if p.is_file()) if path.is_dir() else path.stat().st_size

def compact(repo):
    # Never discard unpushed state or run during a merge/rebase. This checkout is private to the job.
    if git(repo,'status','--porcelain','--untracked-files=no'):return 'skip_dirty'
    if git(repo,'rev-parse','HEAD')!=git(repo,'rev-parse','origin/main'):return 'skip_unpushed'
    git(repo,'fetch','--depth=1','origin','main')
    if git(repo,'rev-parse','HEAD')!=git(repo,'rev-parse','origin/main'):return 'skip_remote_advanced'
    git(repo,'reflog','expire','--expire=now','--all')
    git(repo,'gc','--prune=now')
    return 'compacted'

def maintain(repo=ROOT,do_compact=False):
    cache=Path(tempfile.gettempdir())/'aistavvit-local-writer-3b'
    log=cache/'runtime.log'
    if log.exists() and log.stat().st_size>8*1024**2:
        # The server uses O_APPEND; truncation keeps its existing descriptor valid.
        with log.open('wb'):pass
    report={'free_mb':shutil.disk_usage(repo).free//1024**2,
            'git_mb':size(repo/'.git')//1024**2,'writer_mb':size(cache)//1024**2}
    if do_compact and (report['git_mb']>512 or report['free_mb']<4096):
        report['git_maintenance']=compact(repo)
    report['free_after_mb']=shutil.disk_usage(repo).free//1024**2
    print(json.dumps(report))
    return report

def heartbeat(phase,exit_code=None,repo=ROOT):
    if phase=='running':recover_mirror(repo)
    path=repo/'docs/bot-health.json';path.parent.mkdir(parents=True,exist_ok=True)
    try:record=json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):record={}
    now=datetime.now(timezone.utc).isoformat()
    record.update(updated_at=now,phase=phase,run_id=os.environ.get('GITHUB_RUN_ID',''),
                  run_url='https://github.com/'+os.environ.get('GITHUB_REPOSITORY','horoooos/betbot')+'/actions/runs/'+os.environ.get('GITHUB_RUN_ID',''),
                  free_mb=shutil.disk_usage(repo).free//1024**2)
    if phase=='running':record['started_at']=now
    else:record.update(completed_at=now,exit_code=exit_code)
    temp=path.with_suffix('.tmp');temp.write_text(json.dumps(record,ensure_ascii=False),encoding='utf-8');temp.replace(path)
    return record

def recover_mirror(repo=ROOT):
    """Apply an explicit, reviewed watermark once; never roll back newer delivery state."""
    marker=repo/'data/runtime-recovery.json';statefile=repo/'data/state.json'
    if not marker.exists() or not statefile.exists():return False
    repair=json.loads(marker.read_text(encoding='utf-8'));state=json.loads(statefile.read_text(encoding='utf-8'))
    if state.get('runtime_recovery')==repair.get('id'):return False
    floor=repair.get('confirmed_mirror_source_id')
    if not repair.get('id') or not isinstance(floor,int) or floor<=0:raise ValueError('Invalid reviewed recovery checkpoint')
    state['dz_last']=max(int(state.get('dz_last') or 0),floor)
    state['runtime_recovery']=repair['id']
    temp=statefile.with_suffix('.tmp');temp.write_text(json.dumps(state,ensure_ascii=False),encoding='utf-8');temp.replace(statefile)
    return True

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('mode',choices=['maintain','heartbeat'])
    parser.add_argument('--compact',action='store_true');parser.add_argument('--phase',default='running')
    parser.add_argument('--exit-code',type=int);args=parser.parse_args()
    if args.mode=='heartbeat':heartbeat(args.phase,args.exit_code)
    else:maintain(do_compact=args.compact and os.environ.get('GITHUB_ACTIONS')=='true')
