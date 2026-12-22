"""
Stored results MakeTabs no longer serves.

MakeTabs stopped using Songsterr (2026-12). Tabs built from it (source ==
"songsterr") stay in the database, but they are never shown again: the API
reports them as failed with RETIRED_MESSAGE, so the viewer offers
"regenerate", and the public catalog leaves them out. Regenerating builds
them with the current pipeline.
"""

RETIRED_MESSAGE = (
    "This version was built with a data source MakeTabs no longer uses. "
    "Regenerate it to get MakeTabs' own transcription of the recording."
)

RETIRED_TAB_SOURCES = ("songsterr",)


def tab_is_retired(source: str | None) -> bool:
    return source in RETIRED_TAB_SOURCES
