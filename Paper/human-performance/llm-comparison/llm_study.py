"""LLM comparison against the frozen offline human packet; Python standard library."""
import argparse
import copy
import hashlib
import json
import os
import shlex
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKET = HERE.parent / 'offline'
sys.path.insert(0, str(PACKET))
import study
from model import MAX_ACTIONS, score

SUPPORTED_MODELS = ('gpt-4o-mini-2024-07-18', 'gpt-4o-2024-08-06')
DEFAULT_KEY_FILE = HERE.parents[2] / '.env.local'
ENDPOINT = 'https://api.openai.com/v1/chat/completions'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def create_json(path, value):
    """Exclusive creation: source requests/responses are never overwritten."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def source_paths():
    paths = {'offline/manifest.json': PACKET / 'manifest.json'}
    paths.update({'offline/' + name: PACKET / name for name in read(PACKET / 'manifest.json')})
    paths.update({'llm-comparison/' + name: HERE / name for name in
                  ['llm_study.py', 'config.json', 'Adapter.md', 'Protocol.md']})
    return paths


def validate_config(config):
    if not config['models'] or len(set(config['models'])) != len(config['models']):
        raise ValueError('Models must be nonempty and unique')
    if any(m not in SUPPORTED_MODELS for m in config['models']):
        raise ValueError('This protocol supports only the two pinned GPT-4o snapshots')
    if (config['sessions'] != ['P01', 'P02', 'P03'] or config['max_actions'] != MAX_ACTIONS
            or config['endpoint'] != ENDPOINT or config['temperature'] != 0
            or config['max_completion_tokens'] != 4096 or config['timeout_seconds'] != 60
            or config['history_policy'] != 'practice_only_no_previous_main_trials'
            or config['scoring_policy'] != 'verbatim_no_repair'):
        raise ValueError('Configuration does not match the implemented protocol')


def prepare(folder, models=None):
    tasks, schedule = study.check()
    config = read(HERE / 'config.json')
    if models:
        config['models'] = models
    validate_config(config)
    # Fail before creating anything if the participant schedule has changed shape.
    for session in config['sessions']:
        rows = sorted((r for r in schedule if r['participant_id'] == session), key=lambda r: r['position'])
        if ([r['task_code'] for r in rows[:2]] != ['W01', 'W02']
                or [r['phase'] for r in rows] != ['practice'] * 2 + ['main'] * 12
                or {r['task_code'] for r in rows[2:]} != {f'T{i:02d}' for i in range(1, 13)}
                or [r['position'] for r in rows] != list(range(1, 15))):
            raise ValueError('Expected 2 practice + 12 unique main tasks per session')
    materials = dict(
        instructions=(PACKET / 'participants/Instructions.md').read_text(encoding='utf-8'),
        rules=(PACKET / 'participants/Rules.md').read_text(encoding='utf-8'),
        adapter=(HERE / 'Adapter.md').read_text(encoding='utf-8'),
        cards={c: (PACKET / f'participants/{c}.md').read_text(encoding='utf-8') for c in tasks},
        schedule=schedule,
        practice_references={c: tasks[c]['reference_actions'] + ['End'] for c in ['W01', 'W02']})
    sources = {name: digest(path) for name, path in source_paths().items()}
    folder.mkdir(parents=True, exist_ok=False)
    create_json(folder / 'materials.json', materials)
    create_json(folder / 'run.json', dict(
        config=config, created_utc=study.now(), packet_sha256=digest(PACKET / 'manifest.json'),
        source_sha256=sources, materials_sha256=digest(folder / 'materials.json'),
        planned_calls=len(config['models']) * 42, planned_main_per_model=36,
        python_version=sys.version, status_at_preparation='not_run'))
    (folder / 'run.sha256').write_text(digest(folder / 'run.json') + '\n', encoding='ascii')
    create_json(folder / 'preview_first_request.json', payload(config, config['models'][0],
                messages(materials, [], 'W01')))
    return read(folder / 'run.json')


def check_run(folder):
    study.check()
    if digest(folder / 'run.json') != (folder / 'run.sha256').read_text().strip():
        raise ValueError('Frozen run configuration changed')
    run = read(folder / 'run.json')
    validate_config(run['config'])
    if run['packet_sha256'] != digest(PACKET / 'manifest.json'):
        raise ValueError('Human packet identity changed')
    paths = source_paths()
    if set(paths) != set(run['source_sha256']):
        raise ValueError('Frozen source set changed')
    for name, sha in run['source_sha256'].items():
        if digest(paths[name]) != sha:
            raise ValueError('Frozen source changed: ' + name)
    if digest(folder / 'materials.json') != run['materials_sha256']:
        raise ValueError('Frozen prompt materials changed')
    return run, read(folder / 'materials.json')


def messages(materials, practice_history, code):
    # Entire human documents and task card, unabridged; no main answer keys.
    return [dict(role='system', content=materials['adapter']),
            dict(role='user', content=materials['instructions'] + '\n\n' + materials['rules'])
            ] + copy.deepcopy(practice_history) + [dict(role='user', content=materials['cards'][code])]


def payload(config, model, prompt):
    return dict(model=model, messages=prompt, temperature=config['temperature'],
                max_completion_tokens=config['max_completion_tokens'], n=1, store=False)


def completion(raw, requested_model):
    if raw.get('model') != requested_model:
        raise ValueError('Returned model differs from pinned model')
    choices = raw.get('choices')
    if not isinstance(choices, list) or len(choices) != 1:
        raise ValueError('Expected exactly one completion')
    choice = choices[0]
    msg = choice['message']
    if msg.get('role') != 'assistant' or not isinstance(choice.get('finish_reason'), str):
        raise ValueError('Malformed completion metadata')
    text = msg.get('content')
    if text is not None and not isinstance(text, str):
        raise ValueError('Expected text completion')
    # Refusal / empty / truncated text is a submitted model outcome, not a retry.
    valid_finish = choice['finish_reason'] == 'stop' and not msg.get('refusal') and not msg.get('tool_calls')
    return text or '', bool(valid_finish), choice['finish_reason']


def evaluate_completion(raw, requested_model, entry):
    text, valid_finish, finish = completion(raw, requested_model)
    result = score(entry['initial'], entry['goals'], text.splitlines())
    result['scorer_symbolic_success'] = result['symbolic_success']
    result['finish_reason'] = finish
    if not valid_finish:
        result.update(symbolic_success=False, status='incomplete_or_refused',
                      first_error='api_completion_not_normally_submitted')
    return result


def add_practice(history, materials, code, text, scored):
    if code not in ('W01', 'W02'):
        raise ValueError('Feedback is restricted to practice tasks')
    feedback = ('練習の記号的採点: ' + scored['status'] + ' ' + str(scored['first_error'])
                + '\n参照手順（最短解・唯一の正解ではありません）:\n'
                + '\n'.join(materials['practice_references'][code]))
    history.extend([dict(role='user', content=materials['cards'][code]),
                    dict(role='assistant', content=text), dict(role='user', content=feedback)])


def attempts(folder, model, session, code, expected):
    """Read the append-only trial chain; reject changed prompts and successful resampling."""
    trial = folder / 'trials' / model / session / code
    dirs = sorted(trial.glob('attempt-*'))
    last = None
    for index, directory in enumerate(dirs, 1):
        if directory.name != f'attempt-{index:03d}':
            raise ValueError('Nonconsecutive attempt history')
        req = read(directory / 'request.json')
        if req['payload'] != expected or req['run_sha256'] != digest(folder / 'run.json'):
            raise ValueError('Saved request differs from frozen experiment')
        if index > 1 and not req.get('retry_reason', '').strip():
            raise ValueError('Retry must record a reason')
        if last and last.get('status') == 'ok':
            raise ValueError('Resampling a completed task is forbidden')
        result_path = directory / 'result.json'
        last = read(result_path) if result_path.exists() else dict(status='pending')
        if result_path.exists() and last['request_sha256'] != digest(directory / 'request.json'):
            raise ValueError('Request/result integrity mismatch')
        if last['status'] not in ('ok', 'api_error', 'pending'):
            raise ValueError('Unknown API record status')
        if last['status'] == 'ok':
            completion(last['raw_response'], model)
    return trial, len(dirs), last


def load_key(env_file):
    key = os.environ.get('OPENAI_API_KEY', '').strip()
    if key:
        return key
    if env_file.is_file():
        for line in env_file.read_text(encoding='utf-8').splitlines():
            name, sep, value = line.strip().removeprefix('export ').partition('=')
            if sep and name.strip() == 'OPENAI_API_KEY':
                parts = shlex.split(value, comments=True)
                if len(parts) == 1 and parts[0].strip():
                    return parts[0].strip()
    raise ValueError('OPENAI_API_KEY is absent in environment and selected env file')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def api_call(body, key, timeout):
    request = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode('utf-8'),
        headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=timeout) as response:
        return json.loads(response.read()), response.headers.get('x-request-id')


def run_trials(folder, max_calls, env_file=DEFAULT_KEY_FILE, model_filter=None,
               session_filter=None, retry_reason=None, transport=None):
    run, materials = check_run(folder)
    config = run['config']
    if max_calls < 1:
        raise ValueError('max-calls must be positive')
    if model_filter and model_filter not in config['models']:
        raise ValueError('Model is not in the frozen run')
    if session_filter and session_filter not in config['sessions']:
        raise ValueError('Unknown session')
    if retry_reason is not None and not retry_reason.strip():
        raise ValueError('A retry requires a nonempty reason')
    transport = transport or api_call
    tasks, _ = study.check()
    calls, key = 0, None
    for model in config['models']:
        if model_filter and model_filter != model:
            continue
        for session in config['sessions']:
            if session_filter and session_filter != session:
                continue
            history = []
            schedule = sorted((r for r in materials['schedule'] if r['participant_id'] == session),
                              key=lambda r: r['position'])
            for row in schedule:
                code = row['task_code']
                body = payload(config, model, messages(materials, history, code))
                trial, count, record = attempts(folder, model, session, code, body)
                if not record or record['status'] != 'ok':
                    if calls >= max_calls:
                        return calls
                    if record and not retry_reason:
                        raise ValueError('Unresolved failed/pending API request; inspect records and use '
                                         '--retry-errors REASON only for a deliberate retry')
                    if key is None:
                        key = load_key(env_file)
                    directory = trial / f'attempt-{count + 1:03d}'
                    request_path = directory / 'request.json'
                    create_json(request_path, dict(payload=body, recorded_utc=study.now(),
                        run_sha256=digest(folder / 'run.json'), retry_reason=retry_reason if record else None))
                    start = time.monotonic()
                    record = dict(request_sha256=digest(request_path), recorded_utc=study.now())
                    try:
                        raw, request_id = transport(body, key, config['timeout_seconds'])
                        record.update(raw_response=raw, request_id=request_id)
                        completion(raw, model)
                        record['status'] = 'ok'
                    except Exception as exc:
                        # No exception text, HTTP body or authorization header is logged.
                        record.update(status='api_error', error_type=type(exc).__name__,
                                      http_status=getattr(exc, 'code', None))
                    record['elapsed_seconds'] = time.monotonic() - start
                    create_json(directory / 'result.json', record)
                    calls += 1
                    print(f'{model}/{session}/{code}: {record["status"]}', flush=True)
                    if record['status'] != 'ok':
                        raise ValueError('API request failed; recorded safely; no automatic retry')
                if row['phase'] == 'practice':
                    text, _, _ = completion(record['raw_response'], model)
                    add_practice(history, materials, code, text,
                                 evaluate_completion(record['raw_response'], model, tasks[code]))
    return calls


def metric_row(cohort, subject, row, entry, result, elapsed):
    return dict(cohort=cohort, subject=subject, task_code=row['task_code'], phase=row['phase'],
        position=row['position'], kind=entry['kind'], symbolic_success=result['symbolic_success'],
        status=result['status'], submitted_actions=result['submitted_actions'],
        valid_prefix_actions=result['valid_prefix_actions'], first_error=result['first_error'],
        reference_length=len(entry['reference_actions']), elapsed_seconds=elapsed)


def summarize(folder, human_root=None):
    run, materials = check_run(folder)
    tasks, schedule = study.check()
    rows, coverage, provenance, traces = [], [], {}, []
    human_root = human_root or PACKET / 'responses'
    for row in schedule:
        pid, code = row['participant_id'], row['task_code']
        path = human_root / pid / (code + '.json')
        status = 'not_started'
        if path.exists():
            record = read(path)
            if record['participant_id'] != pid or record['task_code'] != code:
                raise ValueError('Human response identity mismatch')
            status = record['status']
            if status not in ('submitted', 'withdrawn', 'interrupted'):
                raise ValueError('Unknown human response status')
            result = study.evaluate(record, tasks[code])
            provenance['human/' + pid + '/' + code] = digest(path)
            if result is not None:
                rows.append(metric_row('human', pid, row, tasks[code], result, record['elapsed_seconds']))
        coverage.append(dict(cohort='human', subject=pid, task_code=code, phase=row['phase'], status=status))
    for model in run['config']['models']:
        for session in run['config']['sessions']:
            history, practice_complete = [], True
            for row in sorted((r for r in schedule if r['participant_id'] == session), key=lambda r: r['position']):
                code = row['task_code']
                body = payload(run['config'], model, messages(materials, history, code))
                trial = folder / 'trials' / model / session / code
                if not practice_complete and trial.exists():
                    raise ValueError('A later trial exists without completed practice')
                trial, count, record = attempts(folder, model, session, code, body)
                status = record['status'] if record else 'not_started'
                coverage.append(dict(cohort=model, subject=session, task_code=code, phase=row['phase'],
                                     status=status, attempts=count))
                if status == 'ok':
                    result = evaluate_completion(record['raw_response'], model, tasks[code])
                    rows.append(metric_row(model, session, row, tasks[code], result, record['elapsed_seconds']))
                    traces.append(dict(model=model, session=session, task_code=code, **result))
                    if row['phase'] == 'practice':
                        text, _, _ = completion(record['raw_response'], model)
                        add_practice(history, materials, code, text, result)
                elif row['phase'] == 'practice':
                    practice_complete = False
    for path in sorted((folder / 'trials').rglob('*.json')):
        provenance[str(path.relative_to(folder))] = digest(path)
    groups = []
    for cohort in ['human'] + run['config']['models']:
        main = [r for r in rows if r['cohort'] == cohort and r['phase'] == 'main']
        subsets = [('all_main', main, 36)]
        subsets += [('subject/' + s, [r for r in main if r['subject'] == s], 12) for s in ['P01', 'P02', 'P03']]
        subsets += [(kind, [r for r in main if r['kind'] == kind], 18)
                    for kind in ['state_change_task', 'placement_task']]
        subsets += [(c, [r for r in main if r['task_code'] == c], 3) for c in tasks if c.startswith('T')]
        subsets += [('zero_reference', [r for r in main if r['reference_length'] == 0], 6),
                    ('positive_reference', [r for r in main if r['reference_length'] > 0], 30)]
        groups.extend(dict(cohort=cohort, group=name, **study.stats(subset, planned))
                      for name, subset, planned in subsets)
    # Comparable task coverage and action lengths only where both cohorts succeeded.
    comparisons = []
    for model in run['config']['models']:
        for code in sorted(c for c in tasks if c.startswith('T')):
            h = [r for r in rows if r['cohort'] == 'human' and r['task_code'] == code]
            m = [r for r in rows if r['cohort'] == model and r['task_code'] == code]
            hs, ms = study.stats(h, 3), study.stats(m, 3)
            comparisons.append(dict(model=model, task_code=code, human_submitted=len(h), llm_submitted=len(m),
                human_successes=hs['successes'], llm_successes=ms['successes'],
                complete_task=len(h) == len(m) == 3,
                success_rate_difference_llm_minus_human=(ms['symbolic_success_rate'] - hs['symbolic_success_rate'])
                    if len(h) == len(m) == 3 else None,
                human_success_length_mean=hs['success_length_mean'], llm_success_length_mean=ms['success_length_mean'],
                success_length_difference_llm_minus_human=(ms['success_length_mean'] - hs['success_length_mean'])
                    if len(h) == len(m) == 3 and hs['successes'] and ms['successes'] else None))
    totals = [g for g in groups if g['group'] == 'all_main']
    summary = dict(status='complete' if all(g['submitted'] == 36 for g in totals) else 'incomplete',
        measure='symbolic_plan_success_not_VH_execution_success', groups=groups,
        run_sha256=digest(folder / 'run.json'), packet_sha256=run['packet_sha256'],
        generated_utc=study.now(), input_sha256=provenance)
    out = folder / 'summary'
    study.save(out / 'summary.json', summary)
    study.save(out / 'llm_scoring_traces.json', traces)
    study.table(out / 'metrics.csv', groups)
    study.table(out / 'task_comparison.csv', comparisons)
    study.table(out / 'coverage.csv', coverage, ['cohort', 'subject', 'task_code', 'phase', 'status', 'attempts'])
    study.table(out / 'per_trial.csv', rows, ['cohort', 'subject', 'task_code', 'phase', 'position', 'kind',
        'symbolic_success', 'status', 'submitted_actions', 'valid_prefix_actions', 'first_error',
        'reference_length', 'elapsed_seconds'])
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('prepare', help='Freeze protocol and preview prompt; no API or credentials')
    p.add_argument('--run-dir', type=Path, required=True)
    p.add_argument('--models', nargs='+', choices=SUPPORTED_MODELS)
    p = sub.add_parser('check')
    p.add_argument('--run-dir', type=Path, required=True)
    p = sub.add_parser('run')
    p.add_argument('--run-dir', type=Path, required=True)
    p.add_argument('--execute', action='store_true', help='Send paid API requests')
    p.add_argument('--max-calls', type=int, default=1, help='Maximum NEW calls in this invocation')
    p.add_argument('--env-file', type=Path, default=DEFAULT_KEY_FILE)
    p.add_argument('--model', choices=SUPPORTED_MODELS)
    p.add_argument('--session', choices=['P01', 'P02', 'P03'])
    p.add_argument('--retry-errors', metavar='REASON', help='Explicitly retry only failed/pending API requests')
    p = sub.add_parser('summarize')
    p.add_argument('--run-dir', type=Path, required=True)
    p.add_argument('--human-responses', type=Path, help='Default: frozen offline packet responses directory')
    args = parser.parse_args()
    try:
        if args.command == 'prepare':
            run = prepare(args.run_dir, args.models)
            print(f'Prepared {run["planned_calls"]} planned API calls; no calls made.')
        elif args.command == 'check':
            check_run(args.run_dir)
            print('Human packet, LLM sources, configuration and materials hashes valid.')
        elif args.command == 'run':
            if not args.execute:
                parser.error('run requires --execute; prepare/check/summarize never call the API')
            calls = run_trials(args.run_dir, args.max_calls, args.env_file, args.model, args.session, args.retry_errors)
            print(f'{calls} new API calls. Use summarize to inspect coverage; a call cap is not completion.')
        else:
            result = summarize(args.run_dir, args.human_responses)
            print(result['status'])
    except (ValueError, OSError, KeyError, TypeError) as exc:
        # Network/key parsing exceptions must not leak secrets via a traceback.
        if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError):
            print('Stopped: ' + str(exc), file=sys.stderr)
        else:
            print('Stopped: ' + type(exc).__name__ + '; inspect local artifacts.', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
