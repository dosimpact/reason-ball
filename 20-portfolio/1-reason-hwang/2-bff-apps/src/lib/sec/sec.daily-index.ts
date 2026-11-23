import { formatCik, hasDateValue } from './sec.utils';

const archive = 'https://www.sec.gov/Archives/edgar/daily-index';
const reportingForms = new Set(['10-K', '10-K/A', '10-Q', '10-Q/A']);
const easternDate = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit',
});

export type IndexedFiling = { cik: string; accessionNo: string };

export function secIndexToday(now = new Date()): string {
  return easternDate.format(now);
}

export function* indexQuarters(from: string, through: string): Generator<string> {
  if (from > through) return;
  const first = new Date(from + 'T00:00:00Z');
  const quarter = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() - first.getUTCMonth() % 3, 1));
  while (quarter.toISOString().slice(0, 10) <= through) {
    yield `${archive}/${quarter.getUTCFullYear()}/QTR${quarter.getUTCMonth() / 3 + 1}`;
    quarter.setUTCMonth(quarter.getUTCMonth() + 3);
  }
}

export function publishedIndexDates(listing: unknown, from: string, through: string): string[] {
  const items = (listing as { directory?: { item?: unknown } } | null)?.directory?.item;
  if (!Array.isArray(items)) throw new Error('Invalid SEC daily-index directory listing');
  const dates = new Set<string>();
  for (const item of items) {
    const name = item?.name;
    if (typeof name !== 'string') throw new Error('Invalid SEC daily-index directory entry');
    const parts = /^master\.(\d{4})(\d{2})(\d{2})\.idx$/.exec(name);
    if (!parts) continue;
    const date = parts.slice(1).join('-');
    if (date >= from && date <= through && hasDateValue(date)) dates.add(date);
  }
  return [...dates].sort();
}

export function parseDailyIndex(body: string): IndexedFiling[] {
  const lines = body.split(/\r?\n/);
  const header = lines.findIndex(line => /^CIK\|Company Name\|Form Type\|Date Filed\|File\s*Name$/i.test(line.trim()));
  if (header < 0) throw new Error('SEC daily-index header missing');
  const matched = new Map<string, IndexedFiling>();
  for (const line of lines.slice(header + 1)) {
    if (!line.trim() || /^-+$/.test(line.trim())) continue;
    const columns = line.split('|');
    if (columns.length < 5) throw new Error('Invalid SEC daily-index row');
    const cik = columns[0].trim();
    const [form, , path] = columns.slice(-3);
    if (!reportingForms.has(form.trim())) continue;
    const accessionNo = /^edgar\/data\/\d+\/(\d{10}-\d{2}-\d{6})\.txt$/.exec(path.trim())?.[1];
    if (!/^\d{1,10}$/.test(cik) || !accessionNo) throw new Error('Invalid SEC daily-index filing identity');
    const identity = { cik: formatCik(cik), accessionNo };
    matched.set(`${identity.cik}:${accessionNo}`, identity);
  }
  return [...matched.values()];
}
