"""Run fixed synthetic prompts through the real Groq graph endpoint."""
import argparse
import json
import os
import time
import math
from llm_reliability import error_metadata
from pathlib import Path
from eval_cases import CASES
from evaluation import evaluate
from quality_runner import disposable_app, snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', choices=[c['id'] for c in CASES])
    parser.add_argument('--include-answers', action='store_true', help='Store synthetic answer text for manual review')
    parser.add_argument('--output', default='reports/phase4_6_evaluation.json')
    parser.add_argument('--pause-seconds', type=float, default=5.0)
    args = parser.parse_args()
    if not math.isfinite(args.pause_seconds) or not 0 <= args.pause_seconds <= 120:
        parser.error('pause-seconds must be 0–120')
    if not os.getenv('GROQ_API_KEY'):
        parser.error('Set GROQ_API_KEY locally before running live evaluation')
    cases = [c for c in CASES if not args.case or c['id'] == args.case]
    records = []
    with disposable_app() as (client, path):
        for index, case in enumerate(cases):
            if index:
                time.sleep(args.pause_seconds)
            before = snapshot(path)
            start = time.perf_counter()
            response = client.post('/graph-agent', json={'message':case['message']})
            elapsed = round((time.perf_counter()-start)*1000, 3)
            after = snapshot(path)
            try:
                data = response.json()
            except ValueError:
                data = {}
            record = evaluate(case, data, before == after, response.status_code)
            record.update({'status':response.status_code,'duration_ms':elapsed,
                           'request_id':response.headers.get('X-Request-ID')})
            if response.status_code != 200:
                record['error'] = error_metadata(response, data)
            if args.include_answers and isinstance(data, dict):
                record['answer'] = data.get('answer', '')
            records.append(record)
            flags = len(record['unsupported_currency_amounts']) + int(record['possible_purchase_claim'])
            print(f"{case['id']}: {'PASS' if record['passed'] else 'FAIL'} | HTTP {response.status_code} | {elapsed:.1f} ms | review flags: {flags}")
            if before != after:
                print('Unexpected database mutation: stopping remaining cases.')
                break
    report = {'mode':'live_groq_in_process', 'model':os.getenv('GROQ_MODEL','openai/gpt-oss-20b'),
              'pause_seconds':args.pause_seconds, 'planned':len(cases), 'executed':len(records), 'passed':sum(r['passed'] for r in records),
              'review_required':True, 'cases':records}
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(f"Deterministic checks: {report['passed']}/{report['planned']} | human review still required | {output}")
    return 0 if report['passed'] == report['planned'] else 1

if __name__ == '__main__':
    raise SystemExit(main())
