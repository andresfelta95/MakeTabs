"""
Stored results MakeTabs no longer serves.

MakeTabs stopped using Songsterr (2026-12). Rows built from it stay in the
database, but they are never shown again: the API reports them as failed with
RETIRED_MESSAGE, so the viewer offers "regenerate", and the public catalog
leaves them out. Regenerating builds them with the current pipelines.

  tabs       retired when source == "songsterr"
  chiptunes  retired when built before algorithm 3.0.0, the first version
             transcribed by MakeTabs itself (everything earlier came from
             Songsterr or from separated stems). Decided on the version, not
             on chiptune_data, so the catalog never reads the heavy JSON.
"""

RETIRED_MESSAGE = (
    "This version was built with a data source MakeTabs no longer uses. "
    "Regenerate it to get MakeTabs' own transcription of the recording."
)

RETIRED_TAB_SOURCES = ("songsterr",)
# algorithm_version prefixes of chiptunes built before our own transcription
RETIRED_CHIPTUNE_VERSION_PREFIXES = ("0.", "1.", "2.")


def tab_is_retired(source: str | None) -> bool:
    return source in RETIRED_TAB_SOURCES


def chiptune_is_retired(status: str, algorithm_version: str | None) -> bool:
    return status == "done" and (algorithm_version or "0.").startswith(RETIRED_CHIPTUNE_VERSION_PREFIXES)
