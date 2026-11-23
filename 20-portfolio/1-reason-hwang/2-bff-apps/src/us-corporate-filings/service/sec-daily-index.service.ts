import { Injectable, Logger, OnApplicationBootstrap, OnModuleDestroy, ServiceUnavailableException } from '@nestjs/common';
import { HttpStatusError, SecClientService } from '../../lib/sec/sec.client';
import { indexQuarters, parseDailyIndex, publishedIndexDates, secIndexToday } from '../../lib/sec/sec.daily-index';
import { AppConfigService } from '../../shared/config.service';
import { Company } from '../entity/company.entity';
import { FilingBackfillService } from './filing-backfill.service';
import { SecDailyIndexLockedRuns, SecDailyIndexStore } from './sec-daily-index.store';

@Injectable()
export class SecDailyIndexService implements OnApplicationBootstrap, OnModuleDestroy {
  private readonly logger = new Logger(SecDailyIndexService.name);
  private timer?: ReturnType<typeof setInterval>;
  private startingOrRunning = false;
  private nextDiscoveredDate: string | null = null;
  private lastError: string | null = null;

  constructor(
    private readonly config: AppConfigService,
    private readonly sec: SecClientService,
    private readonly filings: FilingBackfillService,
    private readonly store: SecDailyIndexStore,
  ) {}

  onApplicationBootstrap() {
    const interval = this.config.secDailyIndexIntervalMinutes;
    if (!interval) return;
    this.timer = setInterval(() => {
      void this.trigger().catch(error => this.logger.error(error));
    }, interval * 60_000);
  }

  onModuleDestroy() {
    clearInterval(this.timer);
  }

  async trigger(): Promise<{ accepted: boolean }> {
    const startDate = this.config.secDailyIndexStartDate;
    if (!startDate) throw new ServiceUnavailableException('Configure SEC_DAILY_INDEX_START_DATE before starting collection.');
    if (this.startingOrRunning) return { accepted: false };
    this.startingOrRunning = true;

    return new Promise((resolve, reject) => {
      void this.store.withLock(async runs => {
        this.lastError = null;
        resolve({ accepted: true });
        await this.collect(startDate, runs);
      }).then(result => {
        if (!result.acquired) resolve({ accepted: false });
      }).catch(error => {
        this.lastError = this.errorMessage(error);
        this.logger.error(this.lastError);
        reject(error);
      }).finally(() => { this.startingOrRunning = false; });
    });
  }

  async getStatus() {
    const [running, recentRuns] = await Promise.all([this.store.isLocked(), this.store.list()]);
    const startDate = this.config.secDailyIndexStartDate;
    const today = secIndexToday();
    const currentIndexDate = running ? recentRuns.find(run => run.status === 'RUNNING')?.indexDate ?? null : null;
    const success = new Set(startDate ? await this.store.getSucceededDates(startDate, today) : []);
    const nextIndexDate = [
      this.nextDiscoveredDate,
      ...recentRuns.filter(run => run.status !== 'SUCCEEDED').map(run => run.indexDate),
    ].filter((date): date is string => !!date && !!startDate && date >= startDate && date <= today && !success.has(date)).sort()[0] ?? null;

    return {
      enabled: !!startDate, startDate: startDate || null,
      intervalMinutes: this.config.secDailyIndexIntervalMinutes,
      running, currentIndexDate, nextIndexDate, lastError: this.lastError, recentRuns,
    };
  }

  private async collect(startDate: string, runs: SecDailyIndexLockedRuns) {
    const today = secIndexToday();
    const hasTargets = await runs.manager.getRepository(Company).createQueryBuilder('company')
      .where("NULLIF(BTRIM(company.ticker), '') IS NOT NULL").getExists();
    if (!hasTargets) throw new Error('No companies with tickers; sync companies first.');
    const succeeded = new Set(await this.store.getSucceededDates(startDate, today));
    this.nextDiscoveredDate = null;
    for (const quarter of indexQuarters(startDate, today)) {
      let listing: unknown;
      try {
        listing = await this.sec.getJson(`${quarter}/index.json`);
      } catch (error) {
        // A quarter directory may not exist before its first filing is published.
        if (error instanceof HttpStatusError && error.status === 404 && quarter === [...indexQuarters(today, today)][0]) continue;
        throw error;
      }
      for (const date of publishedIndexDates(listing, startDate, today)) {
        if (succeeded.has(date)) continue;
        this.nextDiscoveredDate = date;
        await this.collectDate(quarter, date, runs);
        this.nextDiscoveredDate = null;
      }
    }
  }

  private async collectDate(quarter: string, date: string, runs: SecDailyIndexLockedRuns) {
    const id = await runs.start(date);
    if (!id) return;
    try {
      const index = await this.sec.getText(`${quarter}/master.${date.replaceAll('-', '')}.idx`);
      const counts = await this.filings.collectIndexedFilings(parseDailyIndex(index), runs.manager);
      await runs.succeed(id, counts);
    } catch (error) {
      await runs.fail(id, this.errorMessage(error));
      throw error;
    }
  }

  private errorMessage(error: unknown): string {
    return (error instanceof Error ? error.message : 'SEC daily index collection failed').slice(0, 1000);
  }
}
