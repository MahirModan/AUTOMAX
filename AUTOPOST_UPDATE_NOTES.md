# AutoPost grouping update

Updated `plugins/autopost.py` with:
- Codec-aware variant labels for quality text and buttons (where FFprobe metadata provides codec details).
- Episode-range parsing for `S02E01 TO S02E12` and seasonless ranges such as `E178 TO E250`.
- Range expansion for episode buttons and season/episode summary ranges.
- Seasonless-series grouping without forcing an artificial season number.
- Audio-language comparison across queued files and missing-track notes for episodes.
- Manual `/creatpost` draft slots now use variant labels and expand episode ranges.

Validation: Python syntax compilation passed for all `.py` files in the repository. Runtime integration tests require the project's dependencies and Telegram/FFprobe environment.
