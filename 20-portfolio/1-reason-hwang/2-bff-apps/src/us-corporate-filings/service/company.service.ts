import { BadRequestException, ConflictException, Inject, Injectable, Logger, NotFoundException } from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { Repository } from 'typeorm';
import { MAX_COMPANY_PAGE_SIZE, JobCorrelationOptions, CompanyCollectorFilingsDto, CompanyFilingCountsDto } from '../entity/company.dto';
import { formatCik, formatCorrelation, SEC_CORE_REPORT_FORMS, tryNormalizeCik, tryNormalizeTicker } from '../../lib/sec/sec.utils';
import { CompanyTickerRecord, SecClientService } from '../../lib/sec/sec.client';
import { Company } from '../entity/company.entity';

type CompaniesListOptions = { limit?: number; page?: number; pageSize?: number; cik?: string; ticker?: string; q?: string };
type CompanyFilingStats = { filingCounts: CompanyFilingCountsDto; collectorFilings: CompanyCollectorFilingsDto };

const DEFAULT_LIST_LIMIT = 50;

@Injectable()
export class CompanyService {
  private readonly logger = new Logger(CompanyService.name);
  private static readonly TICKERS_URL = 'https://www.sec.gov/files/company_tickers.json';

  constructor(
    @InjectRepository(Company)
    private readonly companyRepository: Repository<Company>,
    @Inject(SecClientService)
    private readonly secClient: SecClientService,
  ) { }

  async ensureCompany(rawTicker: string) {
    const ticker = tryNormalizeTicker(rawTicker)?.replace(/\./g, '-');
    if (!ticker) throw new BadRequestException('Invalid SEC ticker.');
    const existing = await this.companyRepository.find({ where: { ticker }, take: 2 });
    if (existing.length > 1) throw new ConflictException('Ticker matches multiple stored companies.');
    if (existing.length) return { cik: existing[0].cik, ticker };

    const directory = await this.secClient.getJson<Record<string, CompanyTickerRecord>>(CompanyService.TICKERS_URL);
    const matches = Object.values(directory).filter(row => row?.ticker === ticker);
    if (!matches.length) throw new NotFoundException('Ticker missing from the SEC directory.');
    const issuer = matches[0];
    const cik = tryNormalizeCik(String(issuer.cik_str));
    if (!cik || Number(cik) === 0 || !issuer.title?.trim() || matches.some(row => row.cik_str !== issuer.cik_str)) {
      throw new ConflictException('SEC ticker does not identify one issuer.');
    }
    // A CIK can have several share classes. Preserve an existing ticker and its filing history.
    await this.companyRepository.createQueryBuilder().insert().values({ cik, ticker, name: issuer.title.trim() })
      .orIgnore().execute();
    await this.companyRepository.createQueryBuilder().update().set({ ticker })
      .where("cik = :cik AND NULLIF(BTRIM(ticker), '') IS NULL", { cik }).execute();
    if (!await this.companyRepository.existsBy({ cik, ticker })) {
      throw new ConflictException('SEC issuer already uses another ticker in the local directory.');
    }
    return { cik, ticker };
  }

  async syncCompanies(options: JobCorrelationOptions = {}): Promise<{ syncedCount: number; }> {
    // Refreshes local master company table from SEC ticker snapshot.
    this.logger.log(`Syncing SEC company list${formatCorrelation(options)}...`);
    const payload = await this.secClient.getJson<Record<string, CompanyTickerRecord>>(
      CompanyService.TICKERS_URL,
    );

    const normalizedRows: Array<Partial<Company>> = Object.values(payload)
      .filter((item) => Number.isFinite(item.cik_str) && item.title)
      .map((item) => ({
        cik: formatCik(item.cik_str),
        ticker: item.ticker?.trim()?.toUpperCase() || null,
        name: item.title.trim(),
        sic: null,
      }));

    const deduplicatedByCik = new Map<string, Partial<Company>>();
    for (const row of normalizedRows) {
      deduplicatedByCik.set(row.cik as string, row);
    }
    const rows = Array.from(deduplicatedByCik.values());

    if (rows.length === 0) {
      this.logger.warn(`No companies found in SEC ticker payload${formatCorrelation(options)}.`);
      return { syncedCount: 0 };
    }

    await this.companyRepository.upsert(rows, ['cik']);
    this.logger.log(`Companies synced: ${rows.length}${formatCorrelation(options)}`);
    return { syncedCount: rows.length };
  }

  async listCompanies(options: CompaniesListOptions = {}) {
    const page = options.page ?? 1;
    const pageSize = this.normalizeLimit(options.pageSize ?? options.limit);
    const cik = tryNormalizeCik(options.cik);
    const ticker = tryNormalizeTicker(options.ticker);
    const q = this.normalizeOptionalText(options.q);

    const query = this.companyRepository
      .createQueryBuilder('company')
      .where("NULLIF(BTRIM(company.ticker), '') IS NOT NULL")
      .orderBy('company.updated_at', 'DESC')
      .addOrderBy('company.cik', 'ASC')
      .skip((page - 1) * pageSize)
      .take(pageSize);

    if (cik) {
      query.andWhere('company.cik = :cik', { cik });
    }

    if (ticker) {
      query.andWhere('company.ticker = :ticker', { ticker });
    }

    if (q) {
      const keyword = `%${q}%`;
      query.andWhere('(company.name ILIKE :keyword OR company.ticker ILIKE :keyword)', {
        keyword,
      });
    }

    const [items, totalItems] = await query.getManyAndCount();
    const filingStats = await this.loadFilingStats(items.map(item => item.cik));
    const totalPages = Math.ceil(totalItems / pageSize);
    return {
      items: items.map(item => ({ ...item, ...(filingStats.get(item.cik) ?? emptyFilingStats()) })),
      pagination: { page, pageSize, totalItems, totalPages, hasNextPage: page < totalPages },
    };
  }

  private async loadFilingStats(ciks: string[]) {
    const stats = new Map<string, CompanyFilingStats>();
    if (!ciks.length) return stats;
    const rows = await this.companyRepository.manager.query<{
      cik: string;
      formType: string;
      count: string;
      collectorTotal: string;
      collectorContent: string;
    }[]>(
      `SELECT cik, form_type AS "formType", count(*) AS count,
         count(*) FILTER (WHERE form_type = ANY($2::text[])) AS "collectorTotal",
         count(*) FILTER (WHERE form_type = ANY($2::text[])
           AND document_content IS NOT NULL AND document_content <> '') AS "collectorContent"
       FROM filings WHERE cik = ANY($1::varchar[])
       GROUP BY cik, form_type ORDER BY cik, form_type`,
      [ciks, SEC_CORE_REPORT_FORMS],
    );
    for (const row of rows) {
      const count = Number(row.count);
      const entry = stats.get(row.cik) ?? emptyFilingStats();
      entry.filingCounts.total += count;
      entry.filingCounts.byFormType.push({ formType: row.formType, count });
      entry.collectorFilings.total += Number(row.collectorTotal);
      entry.collectorFilings.content += Number(row.collectorContent);
      stats.set(row.cik, entry);
    }
    return stats;
  }

  private normalizeLimit(raw: number | undefined): number {
    if (raw === undefined || raw === null || !Number.isFinite(raw)) {
      return DEFAULT_LIST_LIMIT;
    }

    const normalized = Math.floor(raw);
    if (normalized <= 0) {
      return DEFAULT_LIST_LIMIT;
    }

    return Math.min(normalized, MAX_COMPANY_PAGE_SIZE);
  }

  private normalizeOptionalText(raw: string | undefined): string | undefined {
    if (!raw) {
      return undefined;
    }

    const trimmed = raw.trim();
    return trimmed.length > 0 ? trimmed : undefined;
  }

}

function emptyFilingStats(): CompanyFilingStats {
  return { filingCounts: { total: 0, byFormType: [] }, collectorFilings: { total: 0, content: 0 } };
}
