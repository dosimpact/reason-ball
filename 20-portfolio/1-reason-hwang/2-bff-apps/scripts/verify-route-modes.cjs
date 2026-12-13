const { execFile, execFileSync, fork } = require('node:child_process');
const { randomUUID } = require('node:crypto');
const { once } = require('node:events');
const fs = require('node:fs');
const { createServer } = require('node:http');
const os = require('node:os');
const path = require('node:path');
const { promisify } = require('node:util');
const { setTimeout: delay } = require('node:timers/promises');

const run = promisify(execFile);
const workspace = path.join(__dirname, '..');
const collection = path.join(workspace, 'tests/bruno-route-modes');

async function serve() {
  require('reflect-metadata');
  const { NestFactory } = require('@nestjs/core');
  const { AppModule } = require('../dist/app.module');
  const { configureAppHttp } = require('../dist/app-http');
  const app = await NestFactory.create(AppModule, { logger: ['error'], abortOnError: false });
  configureAppHttp(app);
  await app.listen(0, '127.0.0.1');
  process.on('disconnect', () => void app.close());
  process.send(await app.getUrl());
}

async function verify() {
  const container = `bff-route-modes-${randomUUID()}`;
  const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), 'bff-route-modes-'));
  const reportDir = path.join(workspace, 'bruno-api-tests/reports');
  fs.mkdirSync(reportDir, { recursive: true });
  const cases = [
    { name: 'local', appEnv: 'local', nodeEnv: 'development', localTools: true, swagger: true },
    { name: 'local-swagger-off', appEnv: 'local', nodeEnv: 'development', localTools: true, swagger: false },
    { name: 'stage', appEnv: 'stage', nodeEnv: 'development', localTools: false, swagger: false },
    { name: 'production', appEnv: 'local', nodeEnv: 'production', localTools: false, swagger: false },
  ];
  const remote = createServer((request, response) => {
    if (request.url !== '/remoteEntry.js') return response.writeHead(404).end();
    response.writeHead(200, { 'Content-Type': 'application/javascript' }).end('export const fixture = true;');
  });
  let containerStarted = false;
  try {
    remote.listen(0, '127.0.0.1');
    await once(remote, 'listening');
    const remoteUrl = `http://127.0.0.1:${remote.address().port}`;
    execFileSync('docker', ['run', '--rm', '-d', '--name', container, '-e', 'POSTGRES_PASSWORD=fixture', '-p', '127.0.0.1::5432', 'postgres:16-alpine'], { stdio: 'ignore' });
    containerStarted = true;
    const port = execFileSync('docker', ['port', container, '5432/tcp'], { encoding: 'utf8' }).trim().split(':').pop();
    for (let attempt = 0; ; attempt++) {
      try {
        execFileSync('docker', ['exec', container, 'pg_isready', '-U', 'postgres'], { stdio: 'ignore' });
        break;
      } catch (error) {
        if (attempt === 59) throw error;
        await delay(500);
      }
    }
    for (const mode of cases) {
      const server = fork(__filename, ['--serve'], {
        cwd: workspace,
        env: {
          ...process.env,
          APP_ENV: mode.appEnv,
          NODE_ENV: mode.nodeEnv,
          LOG_DIR: tempDir,
          STATIC_CACHE_DIR: tempDir,
          DATABASE_URL: `postgresql://postgres:fixture@127.0.0.1:${port}/postgres`,
          CORS_ALLOWED_ORIGINS: 'https://host.example.test',
          API_K_DART: '',
          REMOTES_SERVE_MODE: 'dev',
          REMOTE_TEMPLATE_URL: remoteUrl,
          REMOTE_TODO_URL: remoteUrl,
          SEC_DAILY_INDEX_START_DATE: '',
          SEC_DAILY_INDEX_INTERVAL_MINUTES: '0',
          SEC_MODELING_WORKER_ENABLED: 'false',
          SWAGGER_ENABLED: mode.name === 'local-swagger-off' ? 'false' : 'true',
        },
      });
      const exited = once(server, 'exit');
      try {
        const url = await Promise.race([
          once(server, 'message').then(([value]) => value),
          exited.then(([code]) => { throw new Error(`BFF exited before listening (${code})`); }),
          delay(30_000, null, { ref: false }).then(() => { throw new Error('BFF did not listen'); }),
        ]);
        const command = process.env.BRUNO_CLI ? process.execPath : 'pnpm';
        const prefix = process.env.BRUNO_CLI ? [process.env.BRUNO_CLI] : ['dlx', '@usebruno/cli@4.1.0'];
        const { stdout: result } = await run(command, [
          ...prefix, 'run', '--env-var', `appUrl=${url}`,
          '--env-var', `dartStatus=${mode.localTools ? 503 : 404}`,
          '--env-var', `remoteStatus=${mode.localTools ? 200 : 404}`,
          '--env-var', `overviewStatus=${mode.localTools ? 200 : 404}`,
          '--env-var', `dailyTriggerStatus=${mode.localTools ? 503 : 404}`,
          '--env-var', `documentDownloadStatus=${mode.localTools ? 400 : 404}`,
          '--env-var', `swaggerStatus=${mode.swagger ? 200 : 404}`,
        ], { cwd: collection, encoding: 'utf8', timeout: 120_000 });
        fs.writeFileSync(path.join(reportDir, `route-modes-${mode.name}.log`), result);
        process.stdout.write(`\n${mode.name}\n${result}`);
      } finally {
        if (server.connected) server.disconnect();
        await exited;
      }
    }
  } finally {
    if (remote.listening) {
      remote.closeAllConnections();
      await new Promise(resolve => remote.close(resolve));
    }
    if (containerStarted) execFileSync('docker', ['rm', '-f', container], { stdio: 'ignore' });
    fs.rmSync(tempDir, { recursive: true, force: true });
  }
}

(process.argv.includes('--serve') ? serve() : verify()).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
