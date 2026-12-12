import assert from 'node:assert/strict';
import { mkdtemp, mkdir, rm, symlink, writeFile } from 'node:fs/promises';
import { request } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { once } from 'node:events';
import { test } from 'node:test';
import { createDocsViewer } from './docs-viewer.mjs';

const index = [
  '# 통합 문서',
  '',
  '[별칭](#setup) · [원본](../human-docs/원본.md#기록)',
  '',
  '## 설치 · DEV-001 / SETUP-002',
  '',
  '<a id="setup"></a>',
  '<a name="another-alias"></a>',
  '',
  '숨어 있는 검색 문장',
  '',
  '| 항목 | 상태 |',
  '| --- | --- |',
  '| [참조](#setup) | 통과 |',
  '',
  '- [x] 체크',
  '',
  '각주 참조[^note]',
  '',
  '[^note]: 상세 내용',
  '',
  '![로컬 이미지](../assets/fixture.png)',
  '![원격 이미지](https://example.invalid/image.png)',
  '',
  '[로컬 HTML](../assets/fixture.html) · [외부 문서](https://example.invalid/manual)',
  '',
  '<iframe src="https://example.invalid/embedded"></iframe>',
  '',
  '문장 안의 <a id="inline-alias"></a> 별칭',
  '',
  '<a id="cleanup-001"></a>',
  '',
  '### CLEANUP-001 · 자원 정리',
].join('\n');

async function fixture(t) {
  const directory = await mkdtemp(join(tmpdir(), 'reason-hwang-docs-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  await Promise.all(['stock', 'human-docs', 'assets'].map((folder) => mkdir(join(directory, folder))));
  await Promise.all([
    writeFile(join(directory, 'stock/INDEX.md'), index),
    writeFile(join(directory, 'human-docs/원본.md'), '# 원본\n\n## 기록\n\n숨어 있는 검색 문장'),
    writeFile(join(directory, 'assets/fixture.png'), 'png fixture'),
    writeFile(join(directory, 'assets/fixture.html'), '<h1>로컬 HTML 자료</h1>'),
    writeFile(join(directory, 'private.md'), '# 문서 라이브러리 범위 밖'),
  ]);
  await symlink(join(directory, 'private.md'), join(directory, 'stock/linked.md'));
  const server = await createDocsViewer(directory);
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => new Promise((resolve) => server.close(resolve)));
  return { directory, server, url: `http://127.0.0.1:${server.address().port}` };
}

test('renders GFM, preserves document navigation, and limits active Markdown elements', async (t) => {
  const { url } = await fixture(t);
  const response = await fetch(url);
  assert.equal(response.status, 200);
  const body = await response.text();
  assert.match(body, /<h1 id="section-통합-문서">통합 문서<\/h1>/);
  assert.match(body, /href="\/\?doc=human-docs%2F%EC%9B%90%EB%B3%B8\.md#section-/);
  assert.match(body, /<span id="section-setup"><\/span>/);
  assert.match(body, /<span id="section-another-alias"><\/span>/);
  assert.match(body, /<span id="section-inline-alias"><\/span>/);
  assert.match(body, /href="#section-setup">참조<\/a>/);
  assert.match(body, /<div class="table-scroll"[^>]*><table>/);
  assert.match(body, /type="checkbox" checked disabled/);
  assert.match(body, /href="#user-content-fn-note"[^>]*>/);
  assert.match(body, /class="toc-level-0"><a href="[^"]+">설치<\/a>/);
  assert.match(body, /설치 · DEV-001 \/ SETUP-002<\/h2>/);
  assert.match(body, /src="\/asset\/assets\/fixture\.png"/);
  assert.doesNotMatch(body, /<iframe|src="https:\/\//);
  assert.match(body, /href="https:\/\/example\.invalid\/manual" rel="noopener noreferrer" target="_blank"/);
});

test('searches original text and jumps to the first matching stock section', async (t) => {
  const { directory, url } = await fixture(t);
  const query = encodeURIComponent('검색 문장');
  const response = await fetch(`${url}/api/search?q=${query}`);
  const [stock, note] = await response.json();
  assert.equal(stock.section, '설치 · DEV-001 / SETUP-002');
  assert.match(stock.href, /#section-/);
  assert.equal(note.id, 'human-docs/원본.md');
  assert.equal(note.section, undefined);
  assert.doesNotMatch(note.href, /#section-/);
  const headingMatch = await fetch(`${url}/api/search?q=cleanup-001`);
  const [cleanup] = await headingMatch.json();
  assert.equal(cleanup.section, 'CLEANUP-001 · 자원 정리');
  assert.match(cleanup.href, /#section-cleanup-001-/);
  await writeFile(join(directory, 'human-docs/원본.md'), '# 새 제목\n\n교체된 검색 자료');
  const refreshed = await fetch(`${url}/api/search?q=${query}`);
  assert.equal((await refreshed.json()).length, 1);
});

test('serves local read-only files with restrictive headers', async (t) => {
  const { server, url } = await fixture(t);
  const page = await fetch(url);
  assert.match(page.headers.get('content-security-policy'), /default-src 'none'.*frame-ancestors 'none'/);
  assert.equal(page.headers.get('cross-origin-resource-policy'), 'same-origin');
  assert.equal(page.headers.get('referrer-policy'), 'no-referrer');
  assert.equal(page.headers.has('access-control-allow-origin'), false);
  const outside = await fetch(`${url}/?doc=private.md`);
  assert.equal(outside.status, 404);
  const link = await fetch(`${url}/source?doc=stock%2Flinked.md`);
  assert.equal(link.status, 404);
  const asset = await fetch(`${url}/asset/assets/fixture.png`);
  assert.equal(asset.headers.get('content-type'), 'image/png');
  const download = await fetch(`${url}/asset/assets/fixture.html`);
  assert.equal(download.headers.get('content-type'), 'application/octet-stream');
  assert.match(download.headers.get('content-disposition'), /^attachment;/);
  const original = await fetch(`${url}/source?doc=stock%2FINDEX.md`);
  assert.equal(await original.text(), index);
  assert.match(original.headers.get('content-disposition'), /^attachment;/);
  assert.equal((await fetch(url, { method: 'POST' })).status, 405);
  const status = await new Promise((resolve, reject) => {
    request(url, { headers: { Host: `example.invalid:${server.address().port}` } }, (response) => {
      response.resume();
      resolve(response.statusCode);
    }).on('error', reject).end();
  });
  assert.equal(status, 403);
});
