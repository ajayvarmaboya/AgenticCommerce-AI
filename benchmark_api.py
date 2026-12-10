"""Sequential in-process API timing, not a production load test."""
import argparse
import json
import math
import os
import statistics
import time
from llm_reliability import error_metadata
from pathlib import Path
from quality_runner import disposable_app


def summarize(samples, statuses):
    ordered = sorted(samples)
    if not ordered or len(ordered) != len(statuses):
        raise ValueError('Expected nonempty matched samples and statuses')
    return {'requests':len(samples), 'successes':sum(200 <= s < 300 for s in statuses),
            'errors':sum(not 200 <= s < 300 for s in statuses),
            'error_rate_percent':round(100*sum(not 200 <= s < 300 for s in statuses)/len(samples),2),
            'mean_ms':round(statistics.mean(samples),3), 'p50_ms':round(statistics.median(samples),3),
            'p95_ms':round(ordered[math.ceil(.95*len(ordered))-1],3), 'max_ms':round(max(samples),3),
            'requests_per_second':round(1000*len(samples)/sum(samples),3) if sum(samples)>0 else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--requests',type=int,default=30)
    parser.add_argument('--live-ai',action='store_true')
    parser.add_argument('--ai-requests',type=int,default=3)
    parser.add_argument('--output',default='reports/phase4_6_benchmark.json')
    parser.add_argument('--ai-pause-seconds', type=float, default=5.0)
    args = parser.parse_args()
    if not math.isfinite(args.ai_pause_seconds) or not 0 <= args.ai_pause_seconds <= 120:
        parser.error('ai-pause-seconds must be 0–120')
    if not 1 <= args.requests <= 500 or not 1 <= args.ai_requests <= 20:
        parser.error('requests must be 1–500; ai-requests 1–20')
    if args.live_ai and not os.getenv('GROQ_API_KEY'):
        parser.error('Set GROQ_API_KEY for live AI timing')
    routes = [('GET','/health/live',None,args.requests),('GET','/health/ready',None,args.requests),
              ('POST','/search',{'category':'headphones','budget':100,'quantity':1},args.requests)]
    if args.live_ai:
        routes.append(('POST','/graph-agent',{'message':'Check the inventory of product ID 1.'},args.ai_requests))
    report = {'mode':'sequential_in_process_testclient', 'warmup_per_route':1,'ai_pause_seconds':args.ai_pause_seconds,'endpoints':{}}
    with disposable_app() as (client, _):
        for method, route, body, count in routes:
            def call():
                return client.request(method,route,**({'json':body} if body is not None else {}))
            warmup = call()
            samples, statuses, failures = [], [], []
            if not 200 <= warmup.status_code < 300:
                failures.append(dict(error_metadata(warmup), sample="warmup"))
            for index in range(count):
                if route == "/graph-agent":
                    time.sleep(args.ai_pause_seconds)
                start = time.perf_counter()
                response = call()
                samples.append((time.perf_counter()-start)*1000)
                statuses.append(response.status_code)
                if not 200 <= response.status_code < 300:
                    failures.append(dict(error_metadata(response), sample=index + 1))
            stats = summarize(samples,statuses)
            stats['failures'] = failures
            stats['warmup_status'] = warmup.status_code
            report['endpoints'][method+' '+route] = stats
            print(method,route,json.dumps(stats))
    output = Path(args.output)
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('Saved',output)
    return int(any(v['errors'] or not 200 <= v['warmup_status'] < 300 for v in report['endpoints'].values()))

if __name__ == '__main__':
    raise SystemExit(main())
