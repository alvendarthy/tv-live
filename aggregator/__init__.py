"""tv-live aggregator: merge many live-TV playlists into one channel list.

Design goals:
- Adding a source is a config change (config/sources.json), never a code change.
- The same channel coming from several sources is merged into one canonical
  channel carrying every line (TVBox treats same-name entries as switchable
  lines of one channel).
- Outputs are split by region (cn / overseas / global) so overseas sources
  can be added later without restructuring.
"""
__version__ = "1.0.0"
