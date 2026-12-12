import type { Client } from "@langchain/langgraph-sdk";

type Frame = { id?: string; event: string; data: unknown };
type StreamOptions = {
  client: Client;
  threadId: string;
  signal: AbortSignal;
  runId?: string;
  initial?: AsyncIterable<Frame>;
  lookup?: () => Promise<string | undefined>;
  onRun?: (id: string) => void;
  onReplayStart?: () => void;
};

const incomplete = "리서치 캔버스 실행이 완료되기 전에 연결이 종료되었습니다.";
const gap = "실행 기록 일부가 만료되어 서버에서 결과를 확인합니다.";

async function retryDelay(ms: number, signal: AbortSignal) {
  signal.throwIfAborted();
  await new Promise<void>(resolve => {
    function finish() {
      clearTimeout(timer);
      signal.removeEventListener("abort", finish);
      resolve();
    }
    const timer = setTimeout(finish, ms);
    signal.addEventListener("abort", finish, { once: true });
  });
  signal.throwIfAborted();
}

/** Initial POST is single-shot. Only GET joins may be retried. */
export async function* canvasRunEvents(options: StreamOptions) {
  const { client, threadId, signal, lookup, onRun, onReplayStart } = options;
  let runId = options.runId;
  let cursor = 0;
  let unnumbered = false;
  let completed = false;
  for (let attempt = 0; ; attempt++) {
    signal.throwIfAborted();
    let stream = attempt === 0 ? options.initial : undefined;
    if (!stream) {
      if (!runId) throw new Error(incomplete);
      stream = client.runs.joinStream(threadId, runId, {
        signal, cancelOnDisconnect: false, lastEventId: cursor ? String(cursor) : undefined,
      });
    }
    let terminal = false;
    try {
      for await (const frame of stream) {
        signal.throwIfAborted();
        if (frame.event === "error") {
          terminal = true;
          const data = frame.data as { error?: string; message?: string };
          throw new Error(data?.error === "stream_buffer_gap" ? gap : data?.message ?? "리서치 캔버스 실행에 실패했습니다.");
        }
        if (frame.event === "end") return;
        if (frame.id) {
          const id = Number(frame.id);
          if (!Number.isSafeInteger(id) || id < 1 || id > cursor + 1) {
            terminal = true;
            throw new Error(gap);
          }
          if (id <= cursor) continue;
          cursor = id;
        }
        if (frame.event === "metadata") {
          const id = (frame.data as { run_id?: string })?.run_id;
          if (id && runId && id !== runId) {
            terminal = true;
            throw new Error("다른 실행의 응답이 수신되었습니다.");
          }
          if (id && !runId) {
            runId = id;
            onRun?.(id);
          }
        }
        if (frame.event !== "custom") continue;
        if (!frame.id) unnumbered = true;
        if ((frame.data as { type?: string })?.type === "done") completed = true;
        yield frame.data;
      }
    } catch (error) {
      signal.throwIfAborted();
      if (terminal || attempt >= 3) throw error;
    }
    signal.throwIfAborted();
    if (completed) return;
    if (attempt >= 3) throw new Error(incomplete);
    await retryDelay(250 * 2 ** attempt, signal);
    if (!runId) {
      runId = await lookup?.();
      if (!runId) throw new Error(incomplete);
      onRun?.(runId);
    }
    if (unnumbered) {
      onReplayStart?.();
      cursor = 0;
      unnumbered = false;
    }
  }
}
