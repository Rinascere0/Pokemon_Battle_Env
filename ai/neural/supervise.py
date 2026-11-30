"""Run sequential stages of concurrent jobs with heartbeats and bounded recovery.

Usage: python -m ai.neural.supervise --config pipeline.json --out output_folder
The config contains stages [{name, jobs: [{name, command, env, timeout,
training_state (optional), progress (optional), retries (default 0)}]}].
Only jobs with a completed training_state may automatically resume after failure.
A status older than 30 seconds is stale: check supervisor_pid before trusting it.
"""
import argparse
import json
import os
import signal
import subprocess
import time
import traceback

from ai.neural.training_state import save_json


def run(config, out, interval=5):
    os.makedirs(out, exist_ok=True)
    status_path = os.path.join(out, 'status.json')
    if os.path.exists(status_path):
        raise ValueError('Existing status: use a new output folder to avoid duplicate jobs')
    state = dict(phase='starting', supervisor_pid=os.getpid(), started=time.time(), jobs={})
    handles = {}

    def save():
        state['updated'] = time.time()
        save_json(status_path, state)

    def launch(job, attempt):
        command = list(job['command'])
        if attempt:
            command += ['--resume-training', job['training_state']]
        env = dict(os.environ, **job.get('env', {}))
        log = os.path.join(out, job['name'] + '.log')
        with open(log, 'ab') as stream:
            process = subprocess.Popen(command, cwd=config.get('cwd'), env=env, stdout=stream,
                                       stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                       start_new_session=True)
        handles[job['name']] = process
        previous = state['jobs'].get(job['name'], {}).get('attempts', [])
        state['jobs'][job['name']] = dict(status='running', pid=process.pid, command=command, log=log,
                                         attempt=attempt, attempts=previous, started=time.time())
        save()

    def stop(process):
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                process.wait()
                return
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()

    try:
        for stage in config['stages']:
            state['phase'] = stage['name']
            save()
            for job in stage['jobs']:
                if job['name'] in state['jobs']:
                    raise ValueError('Duplicate job name: ' + job['name'])
                launch(job, 0)
            while True:
                active = False
                for job in stage['jobs']:
                    entry = state['jobs'][job['name']]
                    if entry['status'] != 'running':
                        continue
                    process = handles[job['name']]
                    code = process.poll()
                    if code is None and time.time() - entry['started'] > job.get('timeout', 14400):
                        stop(process)
                        code = process.returncode
                        entry['error'] = 'deadline exceeded'
                    if code is None:
                        active = True
                        progress = job.get('progress')
                        if progress and os.path.isfile(progress):
                            with open(progress) as stream:
                                entry['progress'] = json.load(stream)
                        continue
                    entry.update(exit_code=code, ended=time.time(), status='complete' if code == 0 else 'failed')
                    entry['attempts'].append(dict(pid=process.pid, exit_code=code, started=entry['started'],
                                                   ended=entry['ended'], error=entry.get('error')))
                    save()
                    if code:
                        checkpoint = job.get('training_state')
                        if (entry['attempt'] < job.get('retries', 0) and checkpoint
                                and os.path.isfile(checkpoint) and not entry.get('error')):
                            launch(job, entry['attempt'] + 1)
                            active = True
                        else:
                            raise RuntimeError('%s failed with exit code %s' % (job['name'], code))
                save()
                if not active:
                    break
                time.sleep(interval)
        state['phase'] = 'complete'
    except BaseException:
        state.update(phase='failed', error=traceback.format_exc())
        raise
    finally:
        for name, process in handles.items():
            if process.poll() is None:
                stop(process)
                state['jobs'][name].update(status='cancelled', exit_code=process.returncode, ended=time.time())
        state['ended'] = time.time()
        save()
    return state


def main():
    def terminate(signum, frame):
        raise KeyboardInterrupt('Supervisor received signal %s' % signum)

    signal.signal(signal.SIGTERM, terminate)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--config', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    with open(args.config) as stream:
        run(json.load(stream), args.out)


if __name__ == '__main__':
    main()
