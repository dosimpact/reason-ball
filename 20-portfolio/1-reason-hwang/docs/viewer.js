const nav = document.getElementById('library-nav');
const navToggle = document.getElementById('navigation-toggle');
const search = document.getElementById('doc-search');
const searchForm = search.form;
const panel = document.getElementById('search-panel');
const resultsList = document.getElementById('search-results');
const status = document.getElementById('search-status');
const media = matchMedia('(max-width: 720px)');
const contents = document.querySelector('.contents details');
const article = document.querySelector('.prose');
let pendingSearch;
let debounce;

function showNavigation(open) {
  nav.classList.toggle('is-open', open);
  navToggle.setAttribute('aria-expanded', String(open));
}

function hideSearch() {
  panel.hidden = true;
  clearTimeout(debounce);
  pendingSearch?.abort();
}

async function runSearch(query, signal) {
  try {
    const response = await fetch(`/api/search?q=${encodeURIComponent(query)}`, { signal });
    if (!response.ok) throw new Error('Search unavailable');
    const results = await response.json();
    if (signal.aborted) return;
    resultsList.replaceChildren(...results.map(({ id, title, section, href }) => {
      const item = document.createElement('li');
      const link = document.createElement('a');
      const label = document.createElement('span');
      const path = document.createElement('small');
      label.textContent = title;
      path.textContent = id;
      link.href = href;
      link.append(label);
      if (section) {
        const sectionLabel = document.createElement('span');
        sectionLabel.className = 'search-section';
        sectionLabel.textContent = section;
        link.append(sectionLabel);
      }
      link.append(path);
      item.append(link);
      return item;
    }));
    status.textContent = results.length ? `${results.length}개 문서` : '검색 결과가 없습니다.';
  } catch (error) {
    if (signal.aborted) return;
    status.textContent = '검색을 완료하지 못했습니다. 다시 시도하세요.';
  }
}

function updateSearch(immediately = false) {
  const query = search.value.trim();
  hideSearch();
  if (!query) return;
  panel.hidden = false;
  status.textContent = '검색 중…';
  resultsList.replaceChildren();
  const controller = new AbortController();
  pendingSearch = controller;
  debounce = setTimeout(() => runSearch(query, controller.signal), immediately ? 0 : 140);
}

function updateSection() {
  let id;
  try {
    id = decodeURIComponent(location.hash.slice(1));
  } catch {
    return;
  }
  if (id && !document.getElementById(id)) {
    document.getElementById(`section-${id}`)?.scrollIntoView();
  }
  for (const link of document.querySelectorAll('.contents a')) {
    if (link.hash === location.hash) link.setAttribute('aria-current', 'location');
    else link.removeAttribute('aria-current');
  }
}

navToggle.addEventListener('click', () => {
  const open = navToggle.getAttribute('aria-expanded') === 'true';
  showNavigation(!open);
});
nav.addEventListener('click', (event) => {
  if (event.target.closest('a')) showNavigation(false);
});
search.addEventListener('input', () => updateSearch());
search.addEventListener('focus', () => {
  if (panel.hidden && search.value) updateSearch();
});
search.addEventListener('keydown', (event) => {
  if (event.key === 'ArrowDown' && !panel.hidden) {
    const first = resultsList.querySelector('a');
    if (first) {
      event.preventDefault();
      first.focus();
    }
  }
});
searchForm.addEventListener('submit', (event) => {
  event.preventDefault();
  const first = panel.hidden ? null : resultsList.querySelector('a');
  if (first) location.assign(first.href);
  else updateSearch(true);
});
document.addEventListener('click', (event) => {
  if (!event.target.closest('.search-area')) hideSearch();
  if (!nav.contains(event.target) && !navToggle.contains(event.target)) showNavigation(false);
});
document.addEventListener('keydown', (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault();
    search.focus();
    search.select();
  }
  if (event.key === 'Escape' && !panel.hidden) {
    search.focus();
    hideSearch();
  } else if (event.key === 'Escape' && nav.classList.contains('is-open')) {
    showNavigation(false);
    navToggle.focus();
  }
});
media.addEventListener('change', (event) => {
  showNavigation(false);
  if (contents) contents.open = !event.matches;
});
if (contents && media.matches) contents.open = false;
if (/Mac|iPhone|iPad/.test(navigator.platform)) searchForm.querySelector('kbd').textContent = '⌘ K';
window.addEventListener('hashchange', updateSection);
if (article) updateSection();
