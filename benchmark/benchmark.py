import argparse, json, os, resource, statistics, time
from pathlib import Path
from apps.intelligence.contracts import EvidenceItem
from apps.intelligence.runtime import ExecutionBudget, LexicalRetriever, build_benchmark_graph

class MockProvider:
    def complete(self, role, prompt, *, max_tokens): return f'{role}: synthetic cautious result.'

def rss_mib(): return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
def cgroup_mib(name):
    path = Path('/sys/fs/cgroup') / name
    try:
        value = path.read_text().strip()
        return None if value == 'max' else round(int(value) / 1024 / 1024, 2)
    except (OSError, ValueError): return None
def main():
    parser = argparse.ArgumentParser(); parser.add_argument('--runs', type=int, default=25); parser.add_argument('--hold-seconds', type=float, default=0); parser.add_argument('--mode', choices=('baseline','ai'), default='ai'); args = parser.parse_args()
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.testing')
    import django
    django.setup()
    from config.celery import app
    app.loader.import_default_modules()
    baseline = {'mode': args.mode, 'worker_shape': {'queue': 'ecotrace', 'concurrency': 1}, 'peak_process_rss_mib': round(rss_mib(), 2), 'cgroup_memory_current_mib': cgroup_mib('memory.current'), 'cgroup_memory_peak_mib': cgroup_mib('memory.peak')}
    if args.mode == 'baseline':
        print(json.dumps(baseline), flush=True)
        if args.hold_seconds > 0: time.sleep(args.hold_seconds)
        return
    items = tuple(EvidenceItem(source=x['source'], document_id=x['document_id'], page=x['page'], excerpt=x['excerpt']) for x in json.loads(Path('benchmark/corpus.json').read_text()))
    retrieval = LexicalRetriever(items); latencies=[]
    for _ in range(args.runs):
        start=time.perf_counter(); retrieval.retrieve('water pollution evidence', top_k=2); latencies.append((time.perf_counter()-start)*1000)
    from langgraph.checkpoint.memory import MemorySaver
    started=time.perf_counter(); analyses=[]
    from langgraph.types import Command
    for number in range(args.runs):
        budget=ExecutionBudget(); budget.begin(); graph=build_benchmark_graph(MockProvider(), retrieval, budget, checkpointer=MemorySaver()); config={'configurable': {'thread_id':f'benchmark-{number}'}}
        graph.invoke({'request_text':'synthetic water pollution evidence'}, config=config)
        decision = 'revise' if number % 2 else 'approve'; final=graph.invoke(Command(resume={'decision': decision}), config=config)
        if decision == 'revise': final=graph.invoke(Command(resume={'decision':'approve'}), config=config)
        assert final['approval_status'] == 'approved'; assert budget.provider_calls == (4 if decision == 'revise' else 3)
        analyses.append({'calls': budget.provider_calls, 'revision': decision == 'revise'})
    print(json.dumps({'mode':'ai','execution_seconds':round(time.perf_counter()-started,4),'analyses':len(analyses),'budget_isolated':len(analyses) == args.runs,'provider_calls_per_analysis':[item['calls'] for item in analyses],'peak_process_rss_mib':round(rss_mib(),2),'cgroup_memory_current_mib':cgroup_mib('memory.current'),'cgroup_memory_peak_mib':cgroup_mib('memory.peak'),'retrieval_p50_ms':round(statistics.median(latencies),4),'retrieval_p95_ms':round(sorted(latencies)[int(.95*(len(latencies)-1))],4)}), flush=True)
    if args.hold_seconds > 0: time.sleep(args.hold_seconds)
if __name__ == '__main__': main()
