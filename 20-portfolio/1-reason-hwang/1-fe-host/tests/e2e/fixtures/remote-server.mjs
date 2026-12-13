// Exercise the BFF's real asset rewrite middleware without starting SEC workers.
import { createRequire } from 'node:module';
import { URL } from 'node:url';
import { handleSecRequest } from './sec-collector-server.mjs';
import process from 'node:process';
import { require as load } from 'tsx/cjs/api';

const bff = createRequire(new URL('../../../../2-bff-apps/package.json', import.meta.url));
const app = bff('express')();
const { createRemotesMiddleware } = load('../../../../2-bff-apps/src/remote-delivery/remotes.middleware.ts', import.meta.url);
app.use('/remotes/:name', createRemotesMiddleware());
app.use(handleSecRequest);
const server = app.listen(32980, '127.0.0.1');
for (const signal of ['SIGTERM', 'SIGINT']) {
  process.on(signal, () => server.close(() => process.exit(0)));
}
