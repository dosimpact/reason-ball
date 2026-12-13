"""Checkpoint retention for the stock in-process saver."""

from langgraph.checkpoint.memory import InMemorySaver


def keep_latest_in_memory(saver: InMemorySaver, thread_id: str) -> None:
    namespaces = saver.storage.get(thread_id, {})
    checkpoints = set()
    blobs = set()
    for namespace, entries in namespaces.items():
        if not entries:
            continue
        newest = max(entries)
        checkpoint, metadata, _parent = entries[newest]
        versions = saver.serde.loads_typed(checkpoint)["channel_versions"]
        checkpoints.add((thread_id, namespace, newest))
        blobs.update((thread_id, namespace, channel, version) for channel, version in versions.items())
        entries.clear()
        entries[newest] = (checkpoint, metadata, None)
    for key in list(saver.writes):
        if key[0] == thread_id and key not in checkpoints:
            del saver.writes[key]
    for key in list(saver.blobs):
        if key[0] == thread_id and key not in blobs:
            del saver.blobs[key]
