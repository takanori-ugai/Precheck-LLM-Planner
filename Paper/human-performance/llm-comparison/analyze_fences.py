"""Post-hoc fence-only sensitivity analysis; never change raw responses or strict results."""
import argparse
import copy
import hashlib
from pathlib import Path

import llm_study as llm


def remove_outer_fence(text):
    """Remove exactly two delimiter lines enclosing the entire answer, or change nothing.

    Only ``` and ```text are accepted as opening delimiters. Prose, multiple blocks,
    nested fences, malformed fences, line numbers, and the plan itself stay untouched.
    All other bytes (including whitespace and line endings) are preserved.
    """
    lines = text.splitlines(keepends=True)
    nonempty = [i for i, line in enumerate(lines) if line.strip()]
    if len(nonempty) < 2:
        return text, False
    first, last = nonempty[0], nonempty[-1]
    if lines[first].strip() not in ('```', '```text') or lines[last].strip() != '```':
        return text, False
    if any(line.strip().startswith('```') for line in lines[first + 1:last]):
        return text, False
    return ''.join(line for i, line in enumerate(lines) if i not in (first, last)), True


def analyze(folder, out):
    run, materials = llm.check_run(folder)
    tasks, schedule = llm.study.check()
    rows, traces, coverage = [], [], []
    inputs = {str(path.relative_to(folder)): llm.digest(path)
              for path in [folder / 'run.json', folder / 'materials.json']}
    for model in run['config']['models']:
        for session in run['config']['sessions']:
            history, practice_complete = [], True
            for row in sorted((r for r in schedule if r['participant_id'] == session), key=lambda r: r['position']):
                code = row['task_code']
                body = llm.payload(run['config'], model, llm.messages(materials, history, code))
                trial = folder / 'trials' / model / session / code
                if not practice_complete and trial.exists():
                    raise ValueError('Later trial exists without complete original practice')
                trial, count, record = llm.attempts(folder, model, session, code, body)
                coverage.append(dict(model=model, session=session, task_code=code,
                                     status=record['status'] if record else 'not_started'))
                for path in trial.rglob('*.json'):
                    inputs[str(path.relative_to(folder))] = llm.digest(path)
                if not record or record['status'] != 'ok':
                    if row['phase'] == 'practice':
                        practice_complete = False
                    continue
                raw = record['raw_response']
                text, _, _ = llm.completion(raw, model)
                normalized, changed = remove_outer_fence(text)
                adjusted = copy.deepcopy(raw)
                adjusted['choices'][0]['message']['content'] = normalized
                strict = llm.evaluate_completion(raw, model, tasks[code])
                rescored = llm.evaluate_completion(adjusted, model, tasks[code])
                rows.append(dict(**llm.metric_row(model, session, row, tasks[code], rescored,
                                                 record['elapsed_seconds']),
                    fence_removed=changed, strict_success=strict['symbolic_success'],
                    strict_status=strict['status'], strict_error=strict['first_error'],
                    strict_actions=strict['submitted_actions']))
                source = str((trial / f'attempt-{count:03d}/result.json').relative_to(folder))
                traces.append(dict(model=model, session=session, task_code=code, phase=row['phase'],
                    source=source, source_sha256=inputs[source], fence_removed=changed,
                    raw_text_sha256=hashlib.sha256(text.encode('utf-8')).hexdigest(),
                    normalized_text=normalized, strict=strict, normalized=rescored))
                if row['phase'] == 'practice':
                    # Preserve the ACTUAL experiment history; do not retroactively fix feedback.
                    llm.add_practice(history, materials, code, text, strict)
    groups = []
    for model in run['config']['models']:
        main = [r for r in rows if r['cohort'] == model and r['phase'] == 'main']
        subsets = [('all_main', main, 36),
                   ('zero_reference', [r for r in main if r['reference_length'] == 0], 6),
                   ('positive_reference', [r for r in main if r['reference_length'] > 0], 30)]
        subsets += [(c, [r for r in main if r['task_code'] == c], 3) for c in sorted(tasks) if c.startswith('T')]
        subsets += [('subject/' + s, [r for r in main if r['subject'] == s], 12) for s in run['config']['sessions']]
        for name, subset, planned in subsets:
            groups.append(dict(cohort=model, group=name, **llm.study.stats(subset, planned),
                strict_successes=sum(r['strict_success'] for r in subset),
                fence_removed=sum(r['fence_removed'] for r in subset),
                newly_successful=sum(r['symbolic_success'] and not r['strict_success'] for r in subset)))
    summary = dict(analysis='post_hoc_outer_fence_only_v1', created_utc=llm.study.now(),
        status='complete' if all(g['submitted'] == 36 for g in groups if g['group'] == 'all_main') else 'incomplete',
        scope='LLM-only rescoring of existing outputs; not a rerun or human comparison',
        original_practice_feedback_preserved=True, script_sha256=llm.digest(Path(__file__)),
        packet_sha256=run['packet_sha256'], input_sha256=inputs, groups=groups)
    # Exclusive output directory: cannot replace the original summary or previous analyses.
    out.mkdir(parents=True, exist_ok=False)
    llm.create_json(out / 'summary.json', summary)
    llm.create_json(out / 'traces.json', traces)
    llm.study.table(out / 'metrics.csv', groups)
    llm.study.table(out / 'coverage.csv', coverage)
    fields = ['cohort', 'subject', 'task_code', 'phase', 'position', 'kind', 'symbolic_success',
              'status', 'submitted_actions', 'valid_prefix_actions', 'first_error', 'reference_length',
              'elapsed_seconds', 'fence_removed', 'strict_success', 'strict_status', 'strict_error', 'strict_actions']
    llm.study.table(out / 'per_trial.csv', rows, fields)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    args = parser.parse_args()
    summary = analyze(args.run_dir, args.out_dir)
    for group in summary['groups']:
        if group['group'] == 'all_main':
            print(f'{group["cohort"]}: strict {group["strict_successes"]}/{group["submitted"]}; '
                  f'fence-only {group["successes"]}/{group["submitted"]}')
