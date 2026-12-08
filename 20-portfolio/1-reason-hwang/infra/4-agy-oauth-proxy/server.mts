import { execFile } from 'node:child_process';
import { constants } from 'node:fs';
import { access, mkdtemp, rm } from 'node:fs/promises';
import { createServer, type IncomingMessage } from 'node:http';
import { tmpdir } from 'node:os';
import { delimiter, join } from 'node:path';
import { promisify } from 'node:util';

const execute = promisify(execFile);
const port = Number(process.env.AGY_PROXY_PORT ?? 2891);
const maxBodyBytes = 32 * 1024;
let activeTask: AbortController | undefined;

class RequestError extends Error {
  readonly status: number;

  constructor(status: number, code: string) {
    super(code);
    this.status = status;
  }
}

async function cliAvailable() {
  try {
    await Promise.any((process.env.PATH ?? '').split(delimiter).filter(Boolean)
      .map(dir => access(join(dir, 'agy'), constants.X_OK)));
    return true;
  } catch {
    return false;
  }
}

async function readTask(req: IncomingMessage) {
  if (req.headers['content-type']?.split(';')[0].trim() !== 'application/json') {
    throw new RequestError(415, 'json_required');
  }
  const chunks = [];
  let size = 0;
  for await (const chunk of req.iterator({ destroyOnReturn: false })) {
    size += chunk.length;
    if (size > maxBodyBytes) throw new RequestError(413, 'task_too_large');
    chunks.push(chunk);
  }
  let data;
  try {
    data = JSON.parse(Buffer.concat(chunks).toString('utf8'));
  } catch {
    throw new RequestError(400, 'invalid_json');
  }
  const task = typeof data?.task === 'string' && data.task.trim();
  if (!task || task.startsWith('/') || Object.keys(data).length !== 1) {
    throw new RequestError(400, 'invalid_task');
  }
  return task;
}

async function runTask(task: string, signal: AbortSignal) {
  const cwd = await mkdtemp(join(tmpdir(), 'agy-task-'));
  try {
    const env = { ...process.env };
    // Use the CLI's signed-in account for this process.
    for (const key of ['GEMINI_API_KEY', 'GOOGLE_API_KEY', 'AGY_ADC_AUTH',
      'GOOGLE_GENAI_USE_VERTEXAI', 'GOOGLE_GENAI_USE_ENTERPRISE']) {
      delete env[key];
    }
    const child = execute('agy', ['--sandbox', '--mode', 'plan', '--disable-slash-commands', '--output-format', 'json',
      '--print-timeout', '2m', '--print', 'Task:\n' + task], {
      cwd, env, signal, timeout: 125_000, killSignal: 'SIGKILL', maxBuffer: 2 * 1024 * 1024,
    });
    child.child.stdin?.end();
    const { stdout } = await child;
    const output = JSON.parse(stdout);
    if (output?.status !== 'SUCCESS' || typeof output.response !== 'string') {
      throw new Error('invalid_cli_response');
    }
    return output.response;
  } catch (err) {
    if (err instanceof Error && 'stderr' in err &&
        /authentication required|not authenticated|please (sign|log) in/i.test(String(err.stderr))) {
      throw new RequestError(503, 'login_required');
    }
    if (err instanceof Error && 'code' in err && err.code === 'ENOENT') throw new RequestError(503, 'cli_unavailable');
    if (err instanceof Error && 'killed' in err && err.killed && !signal.aborted) throw new RequestError(504, 'task_timeout');
    throw new RequestError(502, 'task_failed');
  } finally {
    await rm(cwd, { recursive: true, force: true });
  }
}

const server = createServer(async (req, res) => {
  function send(status: number, body: object) {
    res.writeHead(status, { 'content-type': 'application/json', 'cache-control': 'no-store' });
    res.end(JSON.stringify(body));
  }

  try {
    const host = '127.0.0.1:' + req.socket.localPort;
    if (req.headers.host !== host && req.headers.host !== 'localhost:' + req.socket.localPort) {
      throw new RequestError(403, 'local_only');
    }
    if (req.method === 'GET' && req.url === '/health') {
      return send(200, { cliAvailable: await cliAvailable() });
    }
    if (req.method !== 'POST' || req.url !== '/v1/tasks') {
      throw new RequestError(404, 'not_found');
    }
    if (req.headers.origin && req.headers.origin !== 'http://' + req.headers.host) {
      throw new RequestError(403, 'local_only');
    }
    const task = await readTask(req);
    if (activeTask) throw new RequestError(429, 'busy');
    const controller = new AbortController();
    activeTask = controller;
    res.once('close', () => controller.abort());
    try {
      const result = await runTask(task, controller.signal);
      send(200, { result });
    } finally {
      activeTask = undefined;
    }
  } catch (err) {
    if (!res.destroyed) {
      const failure = err instanceof RequestError ? err : new RequestError(500, 'internal_error');
      send(failure.status, { error: failure.message });
    }
  }
});

server.listen(port, '127.0.0.1', () => {
  const address = server.address();
  if (address && typeof address === 'object') {
    console.log('agy task service listening on http://127.0.0.1:' + address.port);
  }
});
for (const signal of ['SIGTERM', 'SIGINT']) {
  process.once(signal, () => {
    activeTask?.abort();
    server.close();
    server.closeAllConnections();
  });
}
