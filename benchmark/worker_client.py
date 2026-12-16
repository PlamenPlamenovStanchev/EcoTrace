from benchmark.worker_app import synthetic_analysis
results = [synthetic_analysis.delay(number) for number in range(20)]
payloads = [result.get(timeout=45) for result in results]
assert all(item['approval'] == 'approved' for item in payloads)
assert [item['calls'] for item in payloads] == [4 if number % 2 else 3 for number in range(20)]
assert len({item['request_text'] for item in payloads}) == 1
print('worker_validation=passed analyses=20 budget_isolation=passed')
