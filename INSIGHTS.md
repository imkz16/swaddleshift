During the cache_bench.py caching test, I observed:
1. caching takes time, needed to add a short sleep to ensure caching workd correctly.
2. Cache's ttft is a bit longer than non-cached. Here are the possible reasons:
    - prefill is a small part of TTFT at 10k tokens, and prefill is fast and parallel, so time a cache hit saves is small
    - cache may go to particular servers, busier server means more queueing.
3. Cache cost less than half that of non-cached results.