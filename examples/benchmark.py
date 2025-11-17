from clockbound import Clockbound
from datetime import datetime, timezone

cb = Clockbound()

print("Clockbound:  ", cb.now())
print("System Clock:", datetime.now(tz=timezone.utc).isoformat())


benchmark_count = 5_000_000
print(f"Benchmarking {benchmark_count} calls to now()...")
start = datetime.now()
for _ in range(benchmark_count):
    cb.now()

end = datetime.now()
print(f"Elapsed time: {end - start}")
print(f"Average time per call: {(end - start) / benchmark_count}")
print("TPS:", benchmark_count / ((end - start).total_seconds()))
