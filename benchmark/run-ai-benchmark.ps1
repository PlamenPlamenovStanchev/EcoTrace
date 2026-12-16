$ErrorActionPreference = 'Stop'
$root = Resolve-Path (Join-Path $PSScriptRoot '..')
$context = Join-Path ([System.IO.Path]::GetTempPath()) ('ecotrace-ai-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $context | Out-Null
try {
  foreach ($path in @('requirements.txt','apps','config','benchmark')) { Copy-Item -Recurse -LiteralPath (Join-Path $root $path) -Destination $context }
  docker build --pull --no-cache --platform linux/amd64 --build-arg INSTALL_AI=false -f "$context/benchmark/Dockerfile.ai-benchmark" -t ecotrace-worker-baseline $context
  docker build --platform linux/amd64 --build-arg INSTALL_AI=true -f "$context/benchmark/Dockerfile.ai-benchmark" -t ecotrace-ai-benchmark $context
  $baselineSize = [int](docker image inspect ecotrace-worker-baseline --format '{{.Size}}')
  $aiSize = [int](docker image inspect ecotrace-ai-benchmark --format '{{.Size}}')
  Write-Output "image_increment_bytes=$($aiSize - $baselineSize)"
  docker run --rm -e LANGGRAPH_STRICT_MSGPACK=true ecotrace-ai-benchmark benchmark/runtime_checks.py
  docker run --rm --memory=400m --memory-swap=400m --cpus=1 ecotrace-worker-baseline benchmark/benchmark.py --mode baseline
  $container = docker run -d -e LANGGRAPH_STRICT_MSGPACK=true --memory=400m --memory-swap=400m --cpus=1 ecotrace-ai-benchmark benchmark/benchmark.py --mode ai --runs 20 --hold-seconds 3
  docker stats --no-stream $container
  docker wait $container
  docker logs $container
  docker rm $container | Out-Null
  docker compose -f "$context/benchmark/docker-compose.worker.yml" up -d
  try {
    Start-Sleep -Seconds 3
    docker compose -f "$context/benchmark/docker-compose.worker.yml" run --rm -e LANGGRAPH_STRICT_MSGPACK=true worker -m benchmark.worker_client
    if ($LASTEXITCODE -ne 0) { throw "worker_client failed with exit code $LASTEXITCODE" }
    $workerId = docker compose -f "$context/benchmark/docker-compose.worker.yml" ps -q worker
    docker stats --no-stream $workerId
    $workerPeak = docker exec $workerId sh -c 'cat /sys/fs/cgroup/memory.peak 2>/dev/null || true'
    Write-Output "worker_cgroup_memory_peak_bytes=$workerPeak"
  } finally { docker compose -f "$context/benchmark/docker-compose.worker.yml" down -v }
} finally { if (Test-Path -LiteralPath $context) { Remove-Item -Recurse -Force -LiteralPath $context } }
