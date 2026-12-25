"""Worker startup window and ownership-claim tests over real runner.submit and queue_lifecycle."""

from contextlib import contextmanager
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import runner


def load_maintained_lifecycle():
    patch_text = (Path(__file__).resolve().parent.parent / 'patches/lifecycle.patch').read_text()
    section = patch_text.split('+++ b/queue_lifecycle.py\n', 1)[1].split('\n--- ', 1)[0]
    source = '\n'.join(line[1:] for line in section.splitlines() if line.startswith('+'))
    module = types.ModuleType('queue_lifecycle')
    exec(compile(source, 'maintained_queue_lifecycle.py', 'exec'), module.__dict__)
    return module


def build_queue_core(lifecycle):
    module = types.ModuleType('queue_core')

    class QueuePaths:
        def __init__(self, data_dir: Path):
            self.data_dir = Path(data_dir)
            self.db_path = self.data_dir / 'queue.db'

        @classmethod
        def from_data_dir(cls, data_dir: Path):
            return cls(data_dir)

    @contextmanager
    def get_db(db_path: Path, *, bootstrap=False):
        conn = sqlite3.connect(db_path, timeout=60.0)
        conn.row_factory = sqlite3.Row
        try:
            if not bootstrap:
                lifecycle.validate_state(conn)
            yield conn
        finally:
            conn.close()

    def collect_task_origin(working_directory: str, agent_name: str | None = None):
        return {'working_directory': working_directory, 'agent_name': agent_name}

    def insert_waiting_task(conn, queue_name, owner_pid, server_id, command, origin):
        stamp = datetime.now().isoformat()
        cur = conn.execute(
            'INSERT INTO queue(queue_name,status,pid,server_id,child_pid,command,'
            'working_directory,worktree_root,repo_name,git_branch,agent_name,'
            'created_at,updated_at,lifecycle_json) '
            'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (queue_name, 'waiting', owner_pid, server_id, None, command,
             origin['working_directory'], origin['working_directory'], 'fixture', 'main',
             origin['agent_name'], stamp, stamp, None),
        )
        task_id = cur.lastrowid
        lifecycle.new_task(conn, task_id, owner_pid)
        return task_id

    module.QueuePaths = QueuePaths
    module.get_db = get_db
    module.collect_task_origin = collect_task_origin
    module.insert_waiting_task = insert_waiting_task
    return module


class FakeChild:
    def __init__(self, poll_fn):
        self._poll_fn = poll_fn

    def poll(self):
        return self._poll_fn()


def fake_process_identity(pid):
    return {'pid': pid, 'pgid': pid, 'birth': [pid, 1], 'zombie': False}


class WorkerStartupWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lifecycle = load_maintained_lifecycle()
        cls.queue_core = build_queue_core(cls.lifecycle)

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.root = Path(self.tmpdir.name).resolve()
        self.state = self.root / 'state'
        self.state.mkdir(mode=0o700)
        self.db_path = self.state / 'queue.db'
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.executescript('''
            CREATE TABLE queue (id INTEGER PRIMARY KEY AUTOINCREMENT, queue_name TEXT, status TEXT,
                pid INTEGER, server_id TEXT, child_pid INTEGER, command TEXT,
                working_directory TEXT, worktree_root TEXT, repo_name TEXT,
                git_branch TEXT, agent_name TEXT, created_at TEXT, updated_at TEXT,
                lifecycle_json TEXT);
            CREATE TABLE task_results (task_id INTEGER PRIMARY KEY, result_json TEXT,
                completed_at TEXT);
        ''')
        self.lifecycle.schema(conn)
        self.lifecycle.configure(conn, {'heavy': 1}, 'process-group', initialize=True)
        conn.commit()
        conn.close()
        self.config = {
            'schema': 1,
            'root': str(self.root),
            'state': str(self.state),
            '_path': str(self.root / 'versions/v1/config.json'),
            '_sha256': 'a' * 64,
        }
        self.repo = str(Path(__file__).resolve().parents[3])
        # Stub macOS-only identity probes so real lifecycle/SQLite tests run on Linux CI and macOS.
        boot_patch = patch.object(self.lifecycle, 'boot_identity', return_value='fixture-boot')
        proc_patch = patch.object(self.lifecycle, 'process_identity', side_effect=fake_process_identity)
        boot_patch.start()
        proc_patch.start()
        self.addCleanup(boot_patch.stop)
        self.addCleanup(proc_patch.stop)

    def claim_in_db(self, operation_id):
        with self.queue_core.get_db(self.db_path) as conn:
            return self.lifecycle.claim_operation(conn, operation_id, self.config['_sha256'])

    def run_submit(self, operation_id, *, on_sleep, poll_fn=lambda: None, queue_seconds=120,
                   execution_seconds=120, wall_start=1_700_000_000.0):
        mono = [0.0]
        wall = [wall_start]
        sleeps = []
        spawn_count = [0]
        original_popen = runner.subprocess.Popen
        original_monotonic = runner.time.monotonic
        original_sleep = runner.time.sleep

        def fake_monotonic():
            if spawn_count[0] == 0:
                return original_monotonic()
            return mono[0]

        def fake_wall():
            return wall[0]

        def fake_sleep(seconds):
            if spawn_count[0] == 0:
                return original_sleep(seconds)
            sleeps.append(seconds)
            mono[0] += seconds
            wall[0] += seconds
            on_sleep(mono[0], operation_id)

        def fake_popen(argv, *args, **kwargs):
            if '_worker' in argv:
                spawn_count[0] += 1
                return FakeChild(poll_fn)
            return original_popen(argv, *args, **kwargs)

        with patch.dict(sys.modules, {'queue_lifecycle': self.lifecycle, 'queue_core': self.queue_core}), \
             patch.object(runner, 'require_active'), \
             patch.object(runner.subprocess, 'Popen', side_effect=fake_popen), \
             patch.object(runner.time, 'monotonic', side_effect=fake_monotonic), \
             patch.object(runner.time, 'time', side_effect=fake_wall), \
             patch.object(self.lifecycle.time, 'time', side_effect=fake_wall), \
             patch.object(runner.time, 'sleep', side_effect=fake_sleep):
            result = runner.submit(
                self.config, operation_id, 'startup-test', ['/usr/bin/true'],
                self.repo, queue_seconds, execution_seconds,
            )
        return result, mono[0], sleeps, spawn_count[0]

    def test_slow_worker_past_old_15s_window_establishes_ownership(self):
        claimed = [False]

        def slow_claim(elapsed, op_id):
            if elapsed >= 20.0 and not claimed[0]:
                claimed[0] = True
                self.assertIsNotNone(self.claim_in_db(op_id))

        result, elapsed, _, spawns = self.run_submit('slow-worker-20s', on_sleep=slow_claim)
        self.assertEqual(spawns, 1)
        self.assertEqual(result['status'], 'queued')
        self.assertIsNotNone(result['worker'])
        self.assertEqual(result['worker']['pid'], os.getpid())
        self.assertFalse(result['capacity_held'])
        self.assertGreaterEqual(elapsed, 20.0)

    def test_exited_worker_fails_immediately_without_waiting_for_window(self):
        result, elapsed, sleeps, spawns = self.run_submit(
            'crashed-worker', on_sleep=lambda elapsed, op_id: None, poll_fn=lambda: 2,
        )
        self.assertEqual(spawns, 1)
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['error'], 'Worker did not establish ownership; inspect log')
        self.assertFalse(result['capacity_held'])
        self.assertEqual(sleeps, [])
        self.assertEqual(elapsed, 0.0)

    def test_timed_out_startup_closes_task_and_blocks_late_worker_claim(self):
        result, elapsed, _, spawns = self.run_submit(
            'hung-worker', on_sleep=lambda elapsed, op_id: None, poll_fn=lambda: None,
        )
        self.assertEqual(spawns, 1)
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['error'], 'Worker did not establish ownership; inspect log')
        self.assertFalse(result['capacity_held'])
        self.assertAlmostEqual(elapsed, 45.0, places=6)

        # Late hung worker waking up after submit timed out must never claim or run.
        self.assertIsNone(self.claim_in_db('hung-worker'))
        with self.queue_core.get_db(self.db_path) as conn:
            row = conn.execute('SELECT worker_json FROM task_operations WHERE operation_id=?',
                               ('hung-worker',)).fetchone()
            self.assertIsNone(row['worker_json'])
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM queue').fetchone()[0], 0)

    def test_short_queue_budget_expires_unclaimed_waiter_before_startup_window(self):
        result, elapsed, _, spawns = self.run_submit(
            'short-queue-stalled', on_sleep=lambda elapsed, op_id: None, poll_fn=lambda: None,
            queue_seconds=20,
        )
        self.assertEqual(spawns, 1)
        self.assertEqual(result['status'], 'queue-timeout')
        self.assertFalse(result['capacity_held'])
        self.assertAlmostEqual(elapsed, 20.0, places=6)
        self.assertIsNone(self.claim_in_db('short-queue-stalled'))

        # A healthy successor submitted right afterward is not blocked by the expired waiter.
        def claim_successor(elapsed_s, op_id):
            if elapsed_s >= 0.025:
                self.claim_in_db(op_id)

        successor, _, _, spawns2 = self.run_submit(
            'healthy-successor', on_sleep=claim_successor, queue_seconds=30,
        )
        self.assertEqual(spawns2, 1)
        self.assertEqual(successor['status'], 'queued')
        self.assertIsNotNone(successor['worker'])
        with self.queue_core.get_db(self.db_path) as conn:
            rows = conn.execute('SELECT id FROM queue ORDER BY id').fetchall()
            self.assertEqual([r['id'] for r in rows], [successor['task_id']])

    def test_second_operation_queues_cleanly_while_late_timed_out_worker_is_refused(self):
        first, _, _, _ = self.run_submit(
            'timed-out-first', on_sleep=lambda elapsed, op_id: None, poll_fn=lambda: None,
        )
        self.assertEqual(first['status'], 'error')

        def claim_second(elapsed, op_id):
            if elapsed >= 0.025:
                self.claim_in_db(op_id)

        second, _, _, spawns = self.run_submit('healthy-second', on_sleep=claim_second)
        self.assertEqual(spawns, 1)
        self.assertEqual(second['status'], 'queued')
        self.assertIsNotNone(second['worker'])

        # Late first worker cannot reclaim or disturb the second operation's queue entry.
        self.assertIsNone(self.claim_in_db('timed-out-first'))
        with self.queue_core.get_db(self.db_path) as conn:
            rows = conn.execute('SELECT id FROM queue').fetchall()
            self.assertEqual([r['id'] for r in rows], [second['task_id']])

    def test_resubmitting_same_id_after_startup_timeout_never_spawns_second_worker(self):
        first, elapsed, _, spawns1 = self.run_submit(
            'no-double-spawn', on_sleep=lambda elapsed, op_id: None, poll_fn=lambda: None,
        )
        self.assertAlmostEqual(elapsed, 45.0, places=6)
        second, _, _, spawns2 = self.run_submit(
            'no-double-spawn', on_sleep=lambda elapsed, op_id: None, poll_fn=lambda: None,
        )
        self.assertEqual(spawns1, 1)
        self.assertEqual(spawns2, 0)
        self.assertEqual(second['task_id'], first['task_id'])
        self.assertEqual(second['status'], 'error')
        self.assertEqual(second['error'], 'Worker did not establish ownership; inspect log')

    def test_worker_claiming_right_at_deadline_is_accepted(self):
        claimed = [False]

        def claim_at_boundary(elapsed, op_id):
            if elapsed >= 45.0 and not claimed[0]:
                claimed[0] = True
                self.assertIsNotNone(self.claim_in_db(op_id))

        result, elapsed, _, _ = self.run_submit('boundary-claim', on_sleep=claim_at_boundary)
        self.assertEqual(result['status'], 'queued')
        self.assertIsNotNone(result['worker'])
        self.assertAlmostEqual(elapsed, 45.0, places=6)

    def test_startup_poll_backs_off_and_clamps_to_deadline(self):
        result, elapsed, sleeps, _ = self.run_submit(
            'backoff-check', on_sleep=lambda elapsed, op_id: None, poll_fn=lambda: None,
        )
        self.assertEqual(result['status'], 'error')
        self.assertEqual(sleeps[:4], [0.025, 0.05, 0.1, 0.2])
        self.assertEqual(sleeps[4], 0.25)
        self.assertLessEqual(max(sleeps), 0.25)
        self.assertLess(len(sleeps), 220)
        self.assertAlmostEqual(elapsed, 45.0, places=6)

    def test_claim_racing_with_timeout_close_leaves_worker_in_control(self):
        original_close = runner._close_unclaimed_waiter

        def claim_just_before_close(conn, lifecycle, operation_id, task_id, result, reason, **kwargs):
            if reason == 'worker_start_failed':
                self.assertIsNotNone(self.claim_in_db(operation_id))
            return original_close(conn, lifecycle, operation_id, task_id, result, reason, **kwargs)

        with patch.object(runner, '_close_unclaimed_waiter', side_effect=claim_just_before_close):
            result, _, _, _ = self.run_submit(
                'race-waiting', on_sleep=lambda elapsed, op_id: None, poll_fn=lambda: None,
            )
        self.assertEqual(result['status'], 'queued')
        self.assertIsNotNone(result['worker'])
        self.assertFalse(result['capacity_held'])
        with self.queue_core.get_db(self.db_path) as conn:
            row = conn.execute('SELECT status FROM queue WHERE id=?', (result['task_id'],)).fetchone()
            self.assertEqual(row['status'], 'waiting')

    def test_admitted_worker_racing_with_timeout_close_stays_running_without_abort(self):
        for case, op_id, queue_seconds, expected_reason in (
            ('startup-timeout', 'race-running-start', 120, 'worker_start_failed'),
            ('queue-timeout', 'race-running-queue', 20, 'queue_timeout'),
        ):
            with self.subTest(case=case):
                original_close = runner._close_unclaimed_waiter

                def admit_just_before_close(conn, lifecycle, operation_id, task_id, result, reason,
                                            _op=op_id, _reason=expected_reason, **kwargs):
                    if reason == _reason:
                        self.assertIsNotNone(self.claim_in_db(_op))
                        admit_time = self.lifecycle.time.time() - 0.125
                        with self.queue_core.get_db(self.db_path) as other, \
                             patch.object(self.lifecycle.time, 'time', return_value=admit_time):
                            other.execute("UPDATE queue SET status='running' WHERE id=?", (task_id,))
                            self.lifecycle.admitted(other, task_id)
                            other.commit()
                    return original_close(conn, lifecycle, operation_id, task_id, result, reason, **kwargs)

                with patch.object(runner, '_close_unclaimed_waiter', side_effect=admit_just_before_close):
                    result, _, _, _ = self.run_submit(
                        op_id, on_sleep=lambda elapsed, op_id: None, poll_fn=lambda: None,
                        queue_seconds=queue_seconds,
                    )
                self.assertEqual(result['status'], 'running')
                self.assertTrue(result['capacity_held'])
                self.assertIsNone(result.get('intended_status'))
                self.assertEqual(result['lifecycle']['state'], 'admitted')
                self.assertIsNotNone(result['worker'])
                with self.queue_core.get_db(self.db_path) as conn:
                    row = conn.execute('SELECT status FROM queue WHERE id=?', (result['task_id'],)).fetchone()
                    self.assertEqual(row['status'], 'running')
                    # Clean up fixture row before next subtest.
                    conn.execute('DELETE FROM queue WHERE id=?', (result['task_id'],))
                    conn.commit()

    def test_wall_clock_rollback_keeps_polling_until_durable_closure(self):
        original_close = runner._close_unclaimed_waiter
        wall_ref = [None]
        rolled_back = [False]

        def rollback_once_before_close(conn, lifecycle, operation_id, task_id, result, reason, **kwargs):
            if reason == 'queue_timeout' and not rolled_back[0]:
                rolled_back[0] = True
                # Simulate NTP stepping wall clock back 1s between outer read and locked recheck.
                wall_ref[0][0] -= 1.0
            return original_close(conn, lifecycle, operation_id, task_id, result, reason, **kwargs)

        mono = [0.0]
        wall = [1_700_000_000.0]
        wall_ref[0] = wall
        spawn_count = [0]
        original_popen = runner.subprocess.Popen
        original_monotonic = runner.time.monotonic
        original_sleep = runner.time.sleep

        def fake_monotonic():
            return original_monotonic() if spawn_count[0] == 0 else mono[0]

        def fake_wall():
            return wall[0]

        def fake_sleep(seconds):
            if spawn_count[0] == 0:
                return original_sleep(seconds)
            mono[0] += seconds
            wall[0] += seconds

        def fake_popen(argv, *args, **kwargs):
            if '_worker' in argv:
                spawn_count[0] += 1
                return FakeChild(lambda: None)
            return original_popen(argv, *args, **kwargs)

        with patch.dict(sys.modules, {'queue_lifecycle': self.lifecycle, 'queue_core': self.queue_core}), \
             patch.object(runner, 'require_active'), \
             patch.object(runner, '_close_unclaimed_waiter', side_effect=rollback_once_before_close), \
             patch.object(runner.subprocess, 'Popen', side_effect=fake_popen), \
             patch.object(runner.time, 'monotonic', side_effect=fake_monotonic), \
             patch.object(runner.time, 'time', side_effect=fake_wall), \
             patch.object(self.lifecycle.time, 'time', side_effect=fake_wall), \
             patch.object(runner.time, 'sleep', side_effect=fake_sleep):
            result = runner.submit(
                self.config, 'clock-rollback', 'startup-test', ['/usr/bin/true'],
                self.repo, 20, 120,
            )
        self.assertTrue(rolled_back[0])
        self.assertEqual(result['status'], 'queue-timeout')
        self.assertFalse(result['capacity_held'])
        self.assertAlmostEqual(mono[0], 21.0, places=6)
        with self.queue_core.get_db(self.db_path) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM queue').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
