# Indexing Performance Update

## Change
- `plugins/index.py`: AutoPost metadata extraction calls within a saved batch now run concurrently with a bounded worker limit of 3 rather than sequentially.
- Exceptions from individual AutoPost metadata tasks are logged; one failed item no longer aborts the batch's remaining metadata work.
- MongoDB bulk insertion (`save_files_bulk`) remains unchanged.

## Why
MediaInfo/FFprobe extraction may involve Telegram media streaming and local probing. Running a few tasks concurrently can reduce batch wall-clock time when network latency dominates, while the concurrency limit avoids opening a large number of streams at once.

## Notes / limitations
- This is bounded concurrency, not a fully detached background queue: the indexing batch still awaits AutoPost metadata extraction.
- The concurrency limit is set to 3 in `plugins/index.py` and can be adjusted after observing CPU, RAM, Telegram bandwidth, and rate limits.
- Python syntax compilation was run. Live Telegram and FFprobe integration tests were not run in this environment.
