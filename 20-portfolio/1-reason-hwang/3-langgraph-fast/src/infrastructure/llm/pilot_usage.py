"""Save token counts without saving model inputs during a live SEC pilot."""
import json
import time
from pathlib import Path

from langchain_core.callbacks import BaseCallbackHandler


class PilotUsage(BaseCallbackHandler):
    run_inline = True

    def __init__(self, folder, mode, model):
        self.path = Path(folder) / f"canvas-{mode}-usage.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.model = model
        self.started = {}

    def on_chat_model_start(self, serialized, messages, *, run_id, metadata=None, **kwargs):
        self.started[run_id] = (time.time(), (metadata or {}).get("thread_id"))

    def _finish(self, run_id, usage, status):
        end = time.time()
        start, thread = self.started.pop(run_id, (None, None))
        record = dict(callId=str(run_id), threadId=thread, start=start, end=end,
                      status=status, model=self.model, usage=usage)
        with self.path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(record) + "\n")

    def on_llm_end(self, response, *, run_id, **kwargs):
        message = response.generations[0][0].message
        self._finish(run_id, getattr(message, "usage_metadata", None), "completed")

    def on_llm_error(self, error, *, run_id, **kwargs):
        self._finish(run_id, None, type(error).__name__)
