import { Injectable } from '@nestjs/common';
import { randomUUID } from 'node:crypto';
import { Between, DataSource, EntityManager, QueryRunner } from 'typeorm';
import { SecDailyIndexCounts, SecDailyIndexRun } from '../entity/sec-daily-index-run.entity';

export type { SecDailyIndexCounts, SecDailyIndexRun } from '../entity/sec-daily-index-run.entity';

// PostgreSQL two-int advisory key reserved for the SEC daily-index collector.
const LOCK_KEY = [1795392000, 1];

export interface SecDailyIndexLockedRuns {
  manager: EntityManager;
  start(indexDate: string): Promise<string | null>;
  succeed(id: string, counts: SecDailyIndexCounts): Promise<void>;
  fail(id: string, error: string): Promise<void>;
}

@Injectable()
export class SecDailyIndexStore {
  constructor(private readonly db: DataSource) {}

  list(limit = 30): Promise<SecDailyIndexRun[]> {
    return this.db.getRepository(SecDailyIndexRun).find({
      order: { startedAt: 'DESC', id: 'DESC' },
      take: limit,
    });
  }

  async getSucceededDates(from: string, to: string): Promise<string[]> {
    const runs = await this.db.getRepository(SecDailyIndexRun).find({
      select: { indexDate: true },
      where: { status: 'SUCCEEDED', indexDate: Between(from, to) },
      order: { indexDate: 'ASC' },
    });
    return runs.map(run => run.indexDate);
  }

  async isLocked(): Promise<boolean> {
    const [row] = await this.db.query(`SELECT EXISTS (
      SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND granted
        AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
        AND classid = $1::oid AND objid = $2::oid AND objsubid = 2
    ) AS locked`, LOCK_KEY);
    return row.locked;
  }

  async withLock<T>(
    work: (runs: SecDailyIndexLockedRuns) => Promise<T>,
  ): Promise<{ acquired: false } | { acquired: true; value: T }> {
    const runner = this.db.createQueryRunner();
    try {
      const acquired = await this.tryLock(runner);
      if (!acquired) return { acquired: false };

      try {
        await this.recoverInterruptedAttempts(runner.manager);
        const value = await work({
          manager: runner.manager,
          start: indexDate => this.start(runner.manager, indexDate),
          succeed: (id, counts) => this.finish(runner.manager, id, { status: 'SUCCEEDED', counts }),
          fail: (id, error) => this.finish(runner.manager, id, { status: 'FAILED', error }),
        });
        return { acquired: true, value };
      } finally {
        await this.unlock(runner);
      }
    } finally {
      await runner.release();
    }
  }

  private async tryLock(runner: QueryRunner): Promise<boolean> {
    await runner.connect();
    try {
      const [row] = await runner.query('SELECT pg_try_advisory_lock($1::int, $2::int) AS acquired', LOCK_KEY);
      return row.acquired;
    } catch (error) {
      await this.closeLockSession(runner);
      throw error;
    }
  }

  private async unlock(runner: QueryRunner): Promise<void> {
    if (runner.isReleased) return;
    try {
      await runner.query('SELECT pg_advisory_unlock($1::int, $2::int)', LOCK_KEY);
    } catch (error) {
      await this.closeLockSession(runner);
      throw error;
    }
  }

  private async closeLockSession(runner: QueryRunner): Promise<void> {
    // Close a session whose lock state is unknown before returning it to the pool.
    if (!runner.isReleased) {
      const connection = await runner.connect();
      await connection.end();
    }
  }

  private async recoverInterruptedAttempts(manager: EntityManager): Promise<void> {
    await manager.getRepository(SecDailyIndexRun).update({ status: 'RUNNING' }, {
      status: 'FAILED',
      finishedAt: () => 'now()',
      error: 'Daily index sync was interrupted before completion',
    });
  }

  private async start(manager: EntityManager, indexDate: string): Promise<string | null> {
    const runs = manager.getRepository(SecDailyIndexRun);
    if (await runs.existsBy({ indexDate, status: 'SUCCEEDED' })) return null;

    const id = randomUUID();
    await runs.insert({ id, indexDate, status: 'RUNNING' });
    return id;
  }

  private async finish(
    manager: EntityManager,
    id: string,
    result: { status: 'SUCCEEDED'; counts: SecDailyIndexCounts } | { status: 'FAILED'; error: string },
  ): Promise<void> {
    const updated = await manager.getRepository(SecDailyIndexRun).update({ id, status: 'RUNNING' }, {
      ...result,
      finishedAt: () => 'now()',
    });
    if (updated.affected !== 1) throw new Error('Daily index attempt is no longer running');
  }
}
