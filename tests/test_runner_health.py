import json,sys,tempfile,unittest,subprocess,os
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import runner_health as health

class RunnerHealthTests(unittest.TestCase):
    def test_reviewed_mirror_checkpoint_is_applied_once_without_rolling_back_newer_state(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);(root/'data').mkdir()
            (root/'data/runtime-recovery.json').write_text(json.dumps({'id':'repair','confirmed_mirror_source_id':12023}))
            state=root/'data/state.json';state.write_text(json.dumps({'dz_last':12000,'forecast':{'preserved':True}}))
            self.assertTrue(health.recover_mirror(root));self.assertFalse(health.recover_mirror(root))
            record=json.loads(state.read_text());self.assertEqual(record['dz_last'],12023);self.assertTrue(record['forecast']['preserved'])
            state.write_text(json.dumps({'dz_last':12050}))
            health.recover_mirror(root);self.assertEqual(json.loads(state.read_text())['dz_last'],12050)
    def test_completed_and_failed_cycles_are_distinguished(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            start=health.heartbeat('running',repo=root)
            done=health.heartbeat('completed',0,repo=root)
            self.assertEqual(done['started_at'],start['started_at']);self.assertEqual(done['exit_code'],0)
            failed=health.heartbeat('failed',124,repo=root)
            self.assertEqual(failed['phase'],'failed');self.assertEqual(failed['exit_code'],124)
            self.assertNotIn('TOKEN',json.dumps(failed))
    def test_dirty_and_unpushed_state_cannot_be_compacted(self):
        with patch.object(health,'git',return_value=' M data/state.json') as git:
            self.assertEqual(health.compact(Path('.')),'skip_dirty');self.assertEqual(git.call_count,1)
        with patch.object(health,'git',side_effect=['','local','remote']) as git:
            self.assertEqual(health.compact(Path('.')),'skip_unpushed');self.assertEqual(git.call_count,3)
    def test_remote_race_does_not_prune_local_commits(self):
        with patch.object(health,'git',side_effect=['','same','same','','old','new']) as git:
            self.assertEqual(health.compact(Path('.')),'skip_remote_advanced')
            self.assertFalse(any('gc' in call.args for call in git.call_args_list))
    def test_real_private_checkout_compacts_without_losing_state(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td);origin=base/'origin';repo=base/'repo'
            env={k:v for k,v in os.environ.items() if not k.startswith('GIT_CONFIG')}
            def run(*args,cwd=base):return subprocess.check_output(['git',*args],cwd=cwd,text=True,env=env).strip()
            run('init','--bare','--initial-branch=main',str(origin));run('clone',origin.as_uri(),str(repo))
            run('config','user.email','qa@example.test',cwd=repo);run('config','user.name','QA',cwd=repo)
            for i in range(3):
                (repo/'state.txt').write_text(str(i));run('add','.',cwd=repo);run('commit','-m',str(i),cwd=repo)
            run('push','origin','main',cwd=repo)
            with patch.object(health,'git',side_effect=lambda repo,*args:run(*args,cwd=repo)):
                self.assertEqual(health.compact(repo),'compacted')
            self.assertEqual((repo/'state.txt').read_text(),'2')
            self.assertEqual(run('rev-list','--count','HEAD',cwd=repo),'1')
