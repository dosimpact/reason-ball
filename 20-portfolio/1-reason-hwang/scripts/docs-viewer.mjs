import { createServer } from 'node:http';
import { readFile, readdir, realpath, stat } from 'node:fs/promises';
import { extname, join, posix, relative, sep } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import GithubSlugger from 'github-slugger';
import rehypeStringify from 'rehype-stringify';
import remarkGfm from 'remark-gfm';
import remarkParse from 'remark-parse';
import remarkRehype from 'remark-rehype';
import { unified } from 'unified';
import { SKIP, visit } from 'unist-util-visit';

const docsDirectory = fileURLToPath(new URL('../docs/', import.meta.url));
const stockIndex = 'stock/INDEX.md';
const supportedRoots = ['stock', 'human-docs'];
const labels = { 'stock': '현재 설계', 'human-docs': '원본 노트' };
const sort = new Intl.Collator('ko', { numeric: true });
const viewerFiles = {
  '/viewer.css': ['viewer.css', 'text/css; charset=utf-8'],
  '/viewer.js': ['viewer.js', 'text/javascript; charset=utf-8'],
};
const images = {
  '.avif': 'image/avif', '.gif': 'image/gif', '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg', '.png': 'image/png', '.svg': 'image/svg+xml',
  '.webp': 'image/webp', '.ico': 'image/vnd.microsoft.icon',
};
const downloads = new Set(['.html', '.htm', '.pdf']);
const markdown = /\.(?:md|markdown)$/i;
const policy = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'";
const headers = {
  'Cache-Control': 'no-store',
  'Content-Security-Policy': policy,
  'Cross-Origin-Resource-Policy': 'same-origin',
  'Referrer-Policy': 'no-referrer',
  'X-Content-Type-Options': 'nosniff',
};

function html(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[character]);
}

function titleText(node) {
  return node.value ?? node.alt ?? node.children?.map(titleText).join('') ?? '';
}

function prepareHeadings(tree) {
  const headings = [];
  const slugger = new GithubSlugger();
  visit(tree, 'heading', (node) => {
    const text = titleText(node);
    if (!text.trim()) return;
    const slug = slugger.slug(text.normalize());
    node.data = { ...node.data, hProperties: { id: sectionId(slug) } };
    headings.push({ text, slug, level: node.depth, offset: node.position.start.offset });
  });
  return headings;
}

function sectionId(fragment) {
  return `section-${fragment}`;
}

function sectionHash(fragment) {
  return `#${encodeURIComponent(sectionId(fragment))}`;
}

function docURL(id, fragment = '') {
  return `/?doc=${encodeURIComponent(id)}${fragment}`;
}

function assetURL(id) {
  return `/asset/${id.split('/').map(encodeURIComponent).join('/')}`;
}

function isVisiblePath(path) {
  return path.split('/').every((segment) =>
    segment && !segment.startsWith('.') && !/[\\\u0000-\u001f\u007f]/u.test(segment),
  );
}

async function listedDocs(root, parts = []) {
  const directory = await readdir(join(root, ...parts), { withFileTypes: true });
  const found = await Promise.all(directory.map(async (entry) => {
    if (!isVisiblePath(entry.name)) return [];
    const path = [...parts, entry.name];
    if (entry.isDirectory()) return listedDocs(root, path);
    return entry.isFile() && markdown.test(entry.name) ? [path.join('/').normalize()] : [];
  }));
  return found.flat();
}

async function fileIn(root, id) {
  if (!isVisiblePath(id)) return undefined;
  try {
    const file = join(root, ...id.split('/'));
    const physicalFile = await realpath(file);
    const actualId = relative(root, physicalFile).split(sep).join('/').normalize();
    if (actualId !== id.normalize()) return undefined;
    if (!(await stat(physicalFile)).isFile()) return undefined;
    return physicalFile;
  } catch (error) {
    if (error.code === 'ENOENT' || error.code === 'ENOTDIR') return undefined;
    throw error;
  }
}

function localTarget(value, id) {
  const match = value.match(/^([^?#]*)(?:\?[^#]*)?(?:#(.*))?$/u);
  if (!match || !match[1] && !match[2]) return undefined;
  try {
    const path = decodeURIComponent(match[1]).normalize();
    const fragment = decodeURIComponent(match[2] ?? '').normalize();
    if (path.includes('\\') || /[\u0000-\u001f\u007f]/u.test(path)) return undefined;
    if (!path) return { path: id, fragment };
    if (path.startsWith('/docs/')) return { path: path.slice('/docs/'.length), fragment };
    if (path.startsWith('/')) return undefined;
    return { path: posix.normalize(posix.join(posix.dirname(id), path)), fragment };
  } catch {
    return undefined;
  }
}

function isAssetPath(id) {
  return isVisiblePath(id) && ['assets', ...supportedRoots].includes(id.split('/')[0]);
}

// Markdown HTML is ignored except empty, explicitly named anchors.
function safeAnchors() {
  return (tree) => {
    visit(tree, 'html', (node, index, parent) => {
      const opening = /<a\s+(?:id|name)=(["'])([\p{L}\p{M}\p{N}_.:-]+)\1\s*>/iu;
      const anchor = new RegExp(`${opening.source}\\s*</a\\s*>`, 'giu');
      const asSpan = (id) => ({
        type: 'text', value: '',
        data: { hName: 'span', hProperties: { id: sectionId(id.normalize()) } },
      });
      const matches = [...node.value.matchAll(anchor)];
      if (matches.length && !node.value.replace(anchor, '').trim()) {
        parent.children.splice(index, 1, ...matches.map((match) => asSpan(match[2])));
        return index + matches.length;
      }
      const start = node.value.match(new RegExp(`^${opening.source}$`, 'iu'));
      const end = parent.children[index + 1];
      if (start && end?.type === 'html' && /^<\/a\s*>$/iu.test(end.value)) {
        parent.children.splice(index, 2, asSpan(start[2]));
        return index + 1;
      }
    });
  };
}

function externalURL(value) {
  if (!/^(?:https?:\/\/|mailto:)/i.test(value)) return undefined;
  try {
    const url = new URL(value);
    return !url.username && !url.password ? url.href : undefined;
  } catch {
    return undefined;
  }
}

function rewriteDocument({ id, files, assets }) {
  return (tree) => {
    visit(tree, 'element', (node, index, parent) => {
      if (node.tagName === 'a' && !Object.hasOwn(node.properties, 'dataFootnoteRef') &&
          !Object.hasOwn(node.properties, 'dataFootnoteBackref')) {
        const url = node.properties.href ?? '';
        const external = externalURL(url);
        if (external) {
          Object.assign(node.properties, { href: external, rel: ['noopener', 'noreferrer'], target: '_blank' });
        } else {
          const target = localTarget(url, id);
          if (target && files.has(target.path)) {
            const hash = target.fragment ? sectionHash(target.fragment) : '';
            node.properties.href = target.path === id && hash ? hash : docURL(target.path, hash);
          } else if (target && assets.has(target.path)) {
            node.properties.href = assetURL(target.path);
            if (target.fragment) node.properties.href += `#${encodeURIComponent(target.fragment)}`;
          } else {
            node.tagName = 'span';
            node.properties = { className: ['unavailable-link'], title: '뷰어에서 열 수 없는 링크' };
          }
        }
      }
      if (node.tagName === 'img') {
        const target = localTarget(node.properties.src ?? '', id);
        if (!target || !assets.has(target.path) || !images[extname(target.path).toLowerCase()]) {
          parent.children[index] = { type: 'text', value: node.properties.alt ?? '' };
          return [SKIP, index + 1];
        }
        Object.assign(node.properties, { src: assetURL(target.path), loading: 'lazy', decoding: 'async' });
      }
      if (node.tagName === 'table' && !parent.properties?.className?.includes('table-scroll')) {
        parent.children[index] = {
          type: 'element', tagName: 'div',
          properties: { className: ['table-scroll'], tabIndex: 0, role: 'region', ariaLabel: '표' },
          children: [node],
        };
        return [SKIP, index];
      }
    });
  };
}

const parser = unified().use(remarkParse).use(remarkGfm);
const firstTitle = (tree) => tree.children.find((node) => node.type === 'heading' && node.depth === 1);
const fileTitle = (id) => posix.basename(id).replace(markdown, '');

function renderSidebar(documents, selected) {
  return supportedRoots.map((source) => {
    const items = documents.filter(({ id }) => id.startsWith(`${source}/`));
    if (!items.length) return '';
    const groups = new Map();
    for (const item of items) {
      const parts = item.id.split('/');
      const group = parts.length > 2 ? parts[1] : '';
      if (!groups.has(group)) groups.set(group, []);
      groups.get(group).push(item);
    }
    const link = ({ id, title }) =>
      `<li><a href="${html(docURL(id))}"${id === selected ? ' aria-current="page"' : ''}>${html(title)}</a></li>`;
    const loose = (groups.get('') ?? []).map(link).join('');
    groups.delete('');
    const folders = [...groups].map(([name, entries]) => {
      const open = entries.some(({ id }) => id === selected) ? ' open' : '';
      return `<details class="folder"${open}><summary>${html(name)}</summary><ul>${entries.map(link).join('')}</ul></details>`;
    }).join('');
    return `<section class="collection"><h2>${labels[source]} <span>${items.length}</span></h2><ul>${loose}</ul>${folders}</section>`;
  }).join('');
}

function renderContents(contents) {
  const items = contents.filter(({ level }) => level > 1);
  if (!items.length) return '';
  const baseLevel = Math.min(...items.map(({ level }) => level));
  const id = '[A-Z]+(?:-[A-Z0-9]+)*-\\d{3}(?:~\\d{3})?';
  const trailingIds = new RegExp(`\\s+·\\s+${id}(?:\\s*/\\s*${id})*$`, 'u');
  const links = items.map(({ level, text, slug }) => {
    const label = text.replace(trailingIds, '');
    return `<li class="toc-level-${Math.min(level - baseLevel, 2)}"><a href="${html(sectionHash(slug))}">${html(label)}</a></li>`;
  }).join('');
  return `<aside class="contents"><details open><summary>페이지 목차</summary><nav aria-label="페이지 목차"><ol>${links}</ol></nav></details></aside>`;
}

function normalizeSearch(value) {
  return value.normalize('NFKC').toLocaleLowerCase('ko');
}

function searchDocuments(documents, query) {
  const words = normalizeSearch(query).split(/\s+/u).filter(Boolean);
  if (!words.length) return [];
  return documents.flatMap(({ id, title, source, headings }) => {
    const name = normalizeSearch(`${title} ${id}`);
    const body = normalizeSearch(source);
    if (!words.every((word) => name.includes(word) || body.includes(word))) return [];
    const section = id.startsWith('stock/') && (
      headings.find(({ level, text }) => level > 1 && words.every((word) => normalizeSearch(text).includes(word))) ??
      headings.find(({ level, offset }, index) => {
        if (level < 2) return false;
        const sectionBody = normalizeSearch(source.slice(offset, headings[index + 1]?.offset));
        return words.some((word) => sectionBody.includes(word)) &&
          words.every((word) => name.includes(word) || sectionBody.includes(word));
      })
    );
    return [{
      id, title, section: section?.text, href: docURL(id, section ? sectionHash(section.slug) : ''),
      rank: words.filter((word) => name.includes(word)).length,
    }];
  }).sort((left, right) => right.rank - left.rank)
    .map(({ id, title, section, href }) => ({ id, title, section, href }));
}

function reply(response, status, type, body, extra = {}) {
  response.writeHead(status, { ...headers, 'Content-Type': type, ...extra });
  response.end(body);
}

function downloadHeaders(id) {
  const filename = encodeURIComponent(posix.basename(id)).replace(/['()]/g, (symbol) =>
    `%${symbol.codePointAt(0).toString(16)}`,
  );
  return { 'Content-Disposition': `attachment; filename*=UTF-8''${filename}` };
}

async function documentPaths(root) {
  const groups = await Promise.all(supportedRoots.map(async (folder) =>
    listedDocs(root, [folder]).catch((error) => {
      if (error.code === 'ENOENT') return [];
      throw error;
    }),
  ));
  const ids = groups.flat().filter((id) => id !== stockIndex).sort(sort.compare);
  if (await fileIn(root, stockIndex)) ids.unshift(stockIndex);
  if (await fileIn(root, 'INDEX.md')) ids.push('INDEX.md');
  return ids;
}

async function assetPaths(root) {
  async function walk(parts) {
    try {
      const entries = await readdir(join(root, ...parts), { withFileTypes: true });
      const paths = await Promise.all(entries.map((entry) => {
        if (!isVisiblePath(entry.name)) return [];
        const path = [...parts, entry.name];
        if (entry.isDirectory()) return walk(path);
        const extension = extname(entry.name).toLowerCase();
        return entry.isFile() && (images[extension] || downloads.has(extension)) ? [path.join('/').normalize()] : [];
      }));
      return paths.flat();
    } catch (error) {
      if (error.code === 'ENOENT') return [];
      throw error;
    }
  }
  return new Set((await Promise.all(['assets', ...supportedRoots].map((folder) => walk([folder])))).flat());
}

export async function createDocsViewer(directory = docsDirectory) {
  const root = await realpath(directory);
  const documentsCache = new Map();
  const page = await readFile(join(docsDirectory, 'viewer.html'), 'utf8');

  async function getDocuments() {
    const ids = await documentPaths(root);
    const knownIds = new Set(ids);
    for (const id of documentsCache.keys()) {
      if (!knownIds.has(id)) documentsCache.delete(id);
    }
    const documents = await Promise.all(ids.map(async (id) => {
      const file = await fileIn(root, id);
      if (!file) return undefined;
      const { mtimeMs, size } = await stat(file);
      const cached = documentsCache.get(id);
      if (cached?.mtimeMs === mtimeMs && cached.size === size) return cached;
      const source = await readFile(file, 'utf8');
      const tree = parser.parse(source);
      const heading = firstTitle(tree);
      const title = (heading && titleText(heading).trim()) || fileTitle(id);
      const doc = { id, title, source, tree, headings: prepareHeadings(tree), mtimeMs, size };
      documentsCache.set(id, doc);
      return doc;
    }));
    return documents.filter(Boolean);
  }

  async function handle(request, response) {
    const text = 'text/plain; charset=utf-8';
    const host = `127.0.0.1:${request.socket.localPort}`;
    if (request.headers.host !== host || !request.url?.startsWith('/') || request.url.startsWith('//')) {
      return reply(response, 403, text, '접근할 수 없는 주소입니다.');
    }
    if (!['GET', 'HEAD'].includes(request.method)) {
      return reply(response, 405, text, '읽기 전용 뷰어입니다.', { Allow: 'GET, HEAD' });
    }
    const url = new URL(request.url, `http://${host}`);
    if (url.pathname === '/favicon.ico') return reply(response, 204, text, '');
    if (Object.hasOwn(viewerFiles, url.pathname)) {
      const [name, type] = viewerFiles[url.pathname];
      return reply(response, 200, type, await readFile(join(docsDirectory, name)));
    }
    if (url.pathname.startsWith('/asset/')) {
      let id;
      try {
        id = decodeURIComponent(url.pathname.slice('/asset/'.length)).normalize();
      } catch {
        return reply(response, 404, text, '파일을 찾을 수 없습니다.');
      }
      const extension = extname(id).toLowerCase();
      const file = isAssetPath(id) && (images[extension] || downloads.has(extension)) && await fileIn(root, id);
      if (!file) return reply(response, 404, text, '파일을 찾을 수 없습니다.');
      const body = await readFile(file);
      if (!images[extension]) return reply(response, 200, 'application/octet-stream', body, downloadHeaders(id));
      return reply(response, 200, images[extension], body, {
        'Content-Security-Policy': "sandbox; default-src 'none'; style-src 'unsafe-inline'",
      });
    }
    if (!['/', '/api/search', '/source'].includes(url.pathname)) {
      return reply(response, 404, text, '페이지를 찾을 수 없습니다.');
    }
    const documents = await getDocuments();
    if (url.pathname === '/api/search') {
      const query = (url.searchParams.get('q') ?? '').trim().slice(0, 200);
      return reply(response, 200, 'application/json; charset=utf-8', JSON.stringify(searchDocuments(documents, query)));
    }
    const requested = url.searchParams.get('doc')?.normalize();
    const selected = requested === undefined ? documents[0] : documents.find(({ id }) => id === requested);
    if (url.pathname === '/source') {
      if (!selected || requested === undefined) return reply(response, 404, text, '문서를 찾을 수 없습니다.');
      return reply(response, 200, text, selected.source, downloadHeaders(selected.id));
    }
    const links = { docs: new Set(documents.map(({ id }) => id)), assets: await assetPaths(root) };
    const title = selected?.title ?? '문서를 찾을 수 없습니다';
    let article = '<h1>문서를 찾을 수 없습니다</h1><p>왼쪽 문서 목록에서 읽을 문서를 선택하세요.</p>';
    if (selected) {
      const renderer = unified()
        .use(safeAnchors)
        .use(remarkRehype, { footnoteLabel: '각주', footnoteBackLabel: (index) => `각주 ${index} 참조로 이동` })
        .use(rewriteDocument, { id: selected.id, files: links.docs, assets: links.assets })
        .use(rehypeStringify);
      const converted = await renderer.run(structuredClone(selected.tree));
      const heading = firstTitle(selected.tree);
      const fallback = heading ? '' : `<h1>${html(title)}</h1>`;
      article = fallback + renderer.stringify(converted);
    }
    const id = selected?.id ?? '';
    const crumbs = id.split('/');
    const section = Object.hasOwn(labels, crumbs[0]) ? labels[crumbs.shift()] : '문서';
    const values = {
      title: html(title),
      navigation: renderSidebar(documents, id),
      path: selected ? `<nav aria-label="문서 위치" class="breadcrumbs"><span>${html(section)}</span>${
        crumbs.slice(0, -1).map((fragment) => `<span>${html(fragment)}</span>`).join('')
      }</nav><a class="source-link" href="/source?doc=${encodeURIComponent(id)}" download>Markdown 원문 <span aria-hidden="true">↓</span></a>` : '',
      article,
      contents: renderContents(selected?.headings ?? []),
    };
    const rendered = page.replace(/<!--viewer:(\w+)-->/g, (_, key) => values[key]);
    return reply(response, selected ? 200 : 404, 'text/html; charset=utf-8', rendered);
  }

  return createServer((request, response) => {
    handle(request, response).catch(() => {
      if (response.headersSent) return response.destroy();
      reply(response, 500, 'text/plain; charset=utf-8', '문서를 불러오지 못했습니다.');
    });
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [flag, port] = process.argv.slice(2);
  if (flag && (flag !== '--port' || !/^\d+$/.test(port ?? '') ||
      Number(port) < 1 || Number(port) > 65535 || process.argv.length !== 4)) {
    console.error('사용법: pnpm docs:view [--port 4173]');
    process.exitCode = 1;
  } else {
    const server = await createDocsViewer();
    server.on('error', (error) => {
      console.error(`문서 뷰어를 시작할 수 없습니다 (${error.code}).`);
      process.exitCode = 1;
    });
    server.listen(port ? Number(port) : 4173, '127.0.0.1', () => {
      console.log(`문서 라이브러리: http://127.0.0.1:${server.address().port}/`);
    });
  }
}
