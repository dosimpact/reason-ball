import { Injectable, ConflictException, NotFoundException } from '@nestjs/common';
import { randomUUID } from 'node:crypto';
import { DataSource, EntityManager } from 'typeorm';
import { SEC_CORE_REPORT_FORMS } from '../../lib/sec/sec.utils';
import { ModelingEvent } from '../../lib/sec-modeling/sec-modeling.client';
import { AppConfigService } from '../../shared/config.service';

const RUN_SELECT = `r.id, r.id AS "runId", j.cik, j.accession_no AS "accessionNo", j.stage,
 r.status, r.config, r.source_hash AS "sourceHash", r.input_generation_id AS "inputGenerationId",
 r.output_generation_id AS "outputGenerationId", r.cancel_requested AS "cancelRequested",
 r.error, r.counts, r.retry_of AS "retryOf", r.created_at AS "createdAt",
 r.started_at AS "startedAt", r.finished_at AS "finishedAt"`;
export interface ModelingRun {
  id: string; runId: string; cik: string; accessionNo: string; stage: number; status: string;
  config: { extractionModel: string }; sourceHash: string; inputGenerationId: string | null;
  outputGenerationId: string | null; cancelRequested: boolean; executionToken?: string;
  [key: string]: any;
}

export interface ModelingFilingFilters {
  cik?: string; q?: string; formType?: string; sourceStatus?: 'all' | 'collected' | 'missing'; completedStages?: number[];
  publications?: Array<{ cik: string; accessionNo: string; stages: Record<string, any> }>;
}
const HAS_SOURCE = `coalesce(octet_length(f.document_content),0)>0`;
const FILING_FILTER = `f.form_type = ANY($5::text[])
  AND NULLIF(BTRIM(c.ticker), '') IS NOT NULL
  AND ($1::text IS NULL OR f.cik=$1)
  AND ($2::text IS NULL
    OR position(lower($2) in lower(c.name)) > 0
    OR position(lower($2) in lower(c.ticker)) > 0
    OR position($2 in f.cik) > 0
    OR position($2 in f.accession_no) > 0)
  AND ($3::text IS NULL OR f.form_type=$3)
  AND ($4::text='all' OR ($4='collected' AND ${HAS_SOURCE}) OR ($4='missing' AND NOT (${HAS_SOURCE})))`;
const COMPLETED_PUBLICATIONS = `
  SELECT DISTINCT publication->>'cik' AS cik, publication->>'accessionNo' AS accession_no, chosen.source_hash
  FROM jsonb_array_elements($7::jsonb) publication
  CROSS JOIN LATERAL (
    SELECT publication->'stages'->(($6::int[])[1])::text->>'sourceHash' AS source_hash
  ) chosen
  WHERE NOT EXISTS (SELECT 1 FROM unnest($6::int[]) selected(stage) WHERE NOT coalesce(
    publication->'stages'->stage::text->>'generationId' IS NOT NULL
    AND publication->'stages'->stage::text->>'sourceHash'=chosen.source_hash
    AND (stage<>2 OR (
      publication->'stages'->'1'->>'generationId' IS NOT NULL
      AND publication->'stages'->'1'->>'sourceHash'=chosen.source_hash
      AND publication->'stages'->'2'->>'inputGenerationId'=publication->'stages'->'1'->>'generationId'
    )), false))`;

function filingScope(filters: ModelingFilingFilters) {
  const values = [filters.cik || null, filters.q || null, filters.formType || null,
    filters.sourceStatus || 'all', SEC_CORE_REPORT_FORMS];
  if (!filters.completedStages?.length) {
    return { sql: `FROM filings f LEFT JOIN companies c USING(cik) WHERE ${FILING_FILTER}`, values };
  }
  // Start with published keys and use the filing primary key for each lookup.
  // LIMIT preserves that lookup plan as the metadata catalog grows.
  return {
    sql: `FROM (${COMPLETED_PUBLICATIONS}) completed
      CROSS JOIN LATERAL (
        SELECT f.* FROM filings f WHERE f.cik=completed.cik AND f.accession_no=completed.accession_no
          AND f.checksum=completed.source_hash AND ${HAS_SOURCE}
        LIMIT 1
      ) f LEFT JOIN companies c ON c.cik=f.cik WHERE ${FILING_FILTER}`,
    values: [...values, filters.completedStages, JSON.stringify(filters.publications || [])],
  };
}

@Injectable()
export class SecModelingStore {
  constructor(private readonly db: DataSource, private readonly settings: AppConfigService) {}

  private completionRead<T>(
    filters: ModelingFilingFilters, read: (db: Pick<EntityManager, 'query'>) => Promise<T>,
  ): Promise<T> {
    if (!filters.completedStages?.length) return read(this.db);
    return this.db.transaction(async manager => {
      await manager.query('SET TRANSACTION READ ONLY');
      // Parallel hash joins can exhaust the collector container's shared memory.
      await manager.query('SET LOCAL max_parallel_workers_per_gather = 0');
      return read(manager);
    });
  }

  private get workerStages() {
    if (this.settings.secModelingWorkerLane === 'source') return [1];
    if (this.settings.secModelingWorkerLane === 'analysis') return [2, 3];
    if (this.settings.secModelingWorkerLane === 'stage-2') return [2];
    if (this.settings.secModelingWorkerLane === 'stage-3') return [3];
    return null;
  }

  private get workerCapacity() {
    if (this.settings.secModelingWorkerLane === 'source') return this.settings.secModelingSourceMaxActive ?? 1;
    if (this.settings.secModelingWorkerLane === 'stage-2') return this.settings.secModelingStage2MaxActive ?? 1;
    return 1;
  }

  async filing(cik: string, accessionNo: string, source = false): Promise<any> {
    const [filing] = await this.db.query(`SELECT f.cik, f.accession_no AS "accessionNo", f.form_type AS "formType",
      to_char(f.filing_date,'YYYY-MM-DD') AS "filingDate", to_char(f.report_date,'YYYY-MM-DD') AS "reportDate", f.filing_url AS "sourceUrl",
      f.checksum AS "sourceHash", c.name AS "companyName", c.ticker,
      (${HAS_SOURCE}) AS "hasSource" ${source ? ', f.document_content AS "sourceHtml", f.accepted_at AS "acceptedAt", f.file_number AS "fileNumber"' : ''}
      FROM filings f LEFT JOIN companies c USING(cik) WHERE f.cik=$1 AND f.accession_no=$2`, [cik, accessionNo]);
    if (!filing) throw new NotFoundException('Filing not found');
    return filing;
  }
  async filings(limit: number, offset: number, cik?: string, filters: ModelingFilingFilters = {}): Promise<any> {
    const { sql, values } = filingScope({ ...filters, cik: cik || filters.cik });
    return this.completionRead(filters, async db => {
      const items = await db.query(`SELECT f.cik, f.accession_no AS "accessionNo", f.form_type AS "formType",
        to_char(f.filing_date,'YYYY-MM-DD') AS "filingDate", to_char(f.report_date,'YYYY-MM-DD') AS "reportDate", f.checksum AS "sourceHash",
        c.name AS "companyName", c.ticker, (${HAS_SOURCE}) AS "hasSource",
        count(*) OVER() AS total ${sql}
        ORDER BY f.filing_date DESC NULLS LAST,f.cik,f.accession_no
        LIMIT $${values.length + 1} OFFSET $${values.length + 2}`, [...values, limit, offset]);
      const total = items.length ? Number(items[0].total) : Number((await db.query(
        `SELECT count(*) AS total ${sql}`, values))[0].total);
      return { items: items.map(({ total, ...item }: any) => item), total, limit, offset };
    });
  }

  async latestRuns(filings: Array<{ cik: string; accessionNo: string }>): Promise<ModelingRun[]> {
    if (!filings.length) return [];
    return this.db.query(`SELECT ${RUN_SELECT} FROM sec_modeling.jobs j
      JOIN sec_modeling.runs r ON r.id=j.latest_run_id
      JOIN unnest($1::text[],$2::text[]) AS wanted(cik,accession_no)
        ON wanted.cik=j.cik AND wanted.accession_no=j.accession_no`,
      [filings.map(f => f.cik), filings.map(f => f.accessionNo)]);
  }

  async overview(filters: ModelingFilingFilters): Promise<any> {
    const statuses = ['QUEUED','RUNNING','SUCCEEDED','FAILED','CANCELLED'];
    const { sql, values } = filingScope(filters);
    const [row] = await this.completionRead(filters, db => db.query(`WITH filtered AS (
      SELECT f.cik,f.accession_no,(${HAS_SOURCE}) AS has_source
      ${sql}
    ), totals AS (
      SELECT count(*) AS filings, count(*) FILTER (WHERE has_source) AS collected
      FROM filtered
    ), stage_counts AS (
      SELECT j.stage, count(*) AS processed,
        ${statuses.map(status => `count(*) FILTER(WHERE r.status='${status}') AS "${status}"`).join(',')}
      FROM sec_modeling.jobs j JOIN sec_modeling.runs r ON r.id=j.latest_run_id
      JOIN filtered f ON f.cik=j.cik AND f.accession_no=j.accession_no
      GROUP BY j.stage
    ) SELECT t.filings AS "totalFilings", t.collected AS "sourceCollected",
      t.filings-t.collected AS "sourceMissing",
      (SELECT jsonb_object_agg(s.stage::text, jsonb_build_object('supported',t.filings,'unsupported',0,
        'latestRuns',jsonb_build_object(${statuses.map(status => `'${status}',coalesce(c."${status}",0)`).join(',')},
          'unprocessed',t.filings-coalesce(c.processed,0))))
       FROM generate_series(1,3) s(stage) LEFT JOIN stage_counts c USING(stage)) AS stages
      FROM totals t`, values));
    const { publications, ...publicFilters } = filters;
    return { scope: 'filtered', filters: publicFilters, totalFilings: Number(row.totalFilings),
      sourceCollected: Number(row.sourceCollected), sourceMissing: Number(row.sourceMissing),
      stages: row.stages, retrievedAt: new Date().toISOString() };
  }
  async create(filing: any, stage: number, config: any, input: string | null, retryOf?: string): Promise<ModelingRun> {
    const id = randomUUID();
    const batchTag = this.settings.secModelingWorkerBatchTag;
    const runConfig = batchTag ? { ...config, batchTag } : config;
    try {
      await this.db.transaction(async manager => {
        const [job] = await manager.query(`INSERT INTO sec_modeling.jobs(id,cik,accession_no,stage)
          VALUES($1,$2,$3,$4) ON CONFLICT(cik,accession_no,stage) DO UPDATE SET cik=EXCLUDED.cik RETURNING id`,
          [randomUUID(), filing.cik, filing.accessionNo, stage]);
        await manager.query(`INSERT INTO sec_modeling.runs(id,job_id,status,config,source_hash,input_generation_id,retry_of)
          VALUES($1,$2,'QUEUED',$3,$4,$5,$6)`, [id, job.id, runConfig, filing.sourceHash, input, retryOf || null]);
        await manager.query('UPDATE sec_modeling.jobs SET latest_run_id=$1 WHERE id=$2', [id, job.id]);
        await manager.query(`INSERT INTO sec_modeling.events(run_id,type,payload) VALUES($1,'queued','{}')`, [id]);
      });
    } catch (error: any) {
      if (error.code === '23505') throw new ConflictException('An active run already exists for this filing and stage');
      throw error;
    }
    return this.run(id);
  }
  async run(id: string): Promise<ModelingRun> {
    const [run] = await this.db.query(`SELECT ${RUN_SELECT} FROM sec_modeling.runs r JOIN sec_modeling.jobs j ON j.id=r.job_id WHERE r.id=$1`, [id]);
    if (!run) throw new NotFoundException('Run not found');
    return run;
  }
  async runs(limit: number, offset: number, cik?: string, accessionNo?: string): Promise<any> {
    const rows = await this.db.query(`SELECT ${RUN_SELECT},count(*) OVER() AS total FROM sec_modeling.runs r
      JOIN sec_modeling.jobs j ON j.id=r.job_id WHERE ($3::text IS NULL OR j.cik=$3) AND ($4::text IS NULL OR j.accession_no=$4)
      ORDER BY r.created_at DESC,r.id DESC LIMIT $1 OFFSET $2`, [limit, offset, cik || null, accessionNo || null]);
    const total = rows.length ? Number(rows[0].total) : Number((await this.db.query(`SELECT count(*) AS total FROM sec_modeling.runs r JOIN sec_modeling.jobs j ON j.id=r.job_id WHERE ($1::text IS NULL OR j.cik=$1) AND ($2::text IS NULL OR j.accession_no=$2)`, [cik || null, accessionNo || null]))[0].total);
    return { items: rows.map(({ total, ...row }: any) => row), total };
  }
  async units(id: string): Promise<{ items: any[]; total: number }> {
    // One snapshot keeps truncation metadata accurate while progress rows are arriving.
    const rows = await this.db.query('SELECT id,status,payload,updated_at AS "updatedAt",count(*) OVER()::int AS total FROM sec_modeling.work_units WHERE run_id=$1 ORDER BY id LIMIT 2000', [id]);
    return { items: rows.map(({ total, ...unit }: any) => unit), total: rows[0]?.total || 0 };
  }
  async events(id: string, cursor: string): Promise<any> {
    await this.run(id);
    const items = await this.db.query('SELECT id::text,type,payload,created_at AS "createdAt" FROM sec_modeling.events WHERE run_id=$1 AND id>$2 ORDER BY id LIMIT 100', [id, cursor]);
    return { items, nextCursor: items[items.length - 1]?.id || cursor };
  }
  async terminalError(id: string): Promise<{ code: string | null; message: string | null } | undefined> {
    const [error] = await this.db.query(`SELECT payload->>'code' AS code,payload->>'message' AS message
      FROM sec_modeling.events WHERE run_id=$1 AND type='error' ORDER BY id DESC LIMIT 1`, [id]);
    return error;
  }
  async claim(): Promise<ModelingRun | null> {
    const token = randomUUID();
    const id = await this.db.transaction(async manager => {
      // Serialize only the short claim across BFF processes, not the HTTP execution.
      await manager.query('SELECT pg_advisory_xact_lock(1794614400)');
      const [[claimed]] = await manager.query(`WITH active_runs AS MATERIALIZED (
        SELECT active.config->>'batchTag' AS tag,current_job.stage,current_job.cik,current_job.accession_no
        FROM sec_modeling.runs active JOIN sec_modeling.jobs current_job ON current_job.id=active.job_id
        WHERE active.status='RUNNING'
      )
      UPDATE sec_modeling.runs SET status='RUNNING', execution_token=$1,
        started_at=now(),lease_until=now()+interval '90 seconds' WHERE id=(
        SELECT pending.id FROM sec_modeling.runs pending JOIN sec_modeling.jobs target ON target.id=pending.job_id
        WHERE pending.status='QUEUED' AND pending.config->>'batchTag' IS NOT DISTINCT FROM $2::text
        AND ($3::smallint[] IS NULL OR target.stage=ANY($3::smallint[]))
        AND (SELECT count(*) FROM active_runs WHERE stage=ANY($3::smallint[]))<$4
        AND NOT EXISTS (
          SELECT 1 FROM active_runs
          WHERE $3::smallint[] IS NULL OR tag IS DISTINCT FROM $2::text
            OR (cik,accession_no)=(target.cik,target.accession_no)
        )
        ORDER BY pending.created_at,pending.id LIMIT 1 FOR UPDATE OF pending SKIP LOCKED) RETURNING id`,
      [token, this.settings.secModelingWorkerBatchTag, this.workerStages, this.workerCapacity]);
      return claimed?.id;
    });
    if (!id) return null;
    return { ...await this.run(id), executionToken: token };
  }
  async heartbeat(id: string, token: string): Promise<boolean> {
    const rows = await this.db.query(`UPDATE sec_modeling.runs SET lease_until=now()+interval '90 seconds'
      WHERE id=$1 AND execution_token=$2 AND status='RUNNING' AND lease_until>now() RETURNING id`, [id, token]);
    return rows[1] > 0;
  }
  async progress(run: ModelingRun, event: ModelingEvent): Promise<void> {
    await this.db.transaction(async manager => {
      const rows = await manager.query(`SELECT id FROM sec_modeling.runs WHERE id=$1 AND execution_token=$2
        AND status='RUNNING' AND lease_until>now() FOR UPDATE`, [run.id, run.executionToken]);
      if (!rows.length) throw new Error('Execution lease lost');
      await manager.query('INSERT INTO sec_modeling.events(run_id,type,payload) VALUES($1,$2,$3)', [run.id, event.type, event]);
      if (event.workUnitId) await manager.query(`INSERT INTO sec_modeling.work_units(run_id,id,status,payload) VALUES($1,$2,$3,$4)
        ON CONFLICT(run_id,id) DO UPDATE SET status=EXCLUDED.status,payload=EXCLUDED.payload,updated_at=now()`,
        [run.id, event.workUnitId, event.status || 'RUNNING', event]);
    });
  }
  async finish(run: ModelingRun, status: string, result: any, reconciled = false): Promise<boolean> {
    return this.db.transaction(async manager => {
      const updated = await manager.query(`UPDATE sec_modeling.runs SET status=$3,finished_at=now(),lease_until=NULL,
        output_generation_id=$4,counts=$5,error=$6 WHERE id=$1 AND execution_token=$2 AND status='RUNNING' AND ($7 OR lease_until>now()) RETURNING id`,
        [run.id, run.executionToken, status, result.generationId || null, result.counts || null,
          status === 'FAILED' ? { code: result.code || 'EXECUTION_FAILED', message: result.message || 'Execution failed' } : null, reconciled]);
      if (updated[1]) {
        await this.settleUnits(manager, run.id, status, result);
        await manager.query('INSERT INTO sec_modeling.events(run_id,type,payload) VALUES($1,$2,$3)', [run.id, status.toLowerCase(), result]);
      }
      return updated[1] > 0;
    });
  }
  async cancel(id: string): Promise<ModelingRun> {
    await this.db.transaction(async manager => {
      const updated = await manager.query(`UPDATE sec_modeling.runs SET cancel_requested=true,
        finished_at=CASE WHEN status='QUEUED' THEN now() ELSE finished_at END,
        status=CASE WHEN status='QUEUED' THEN 'CANCELLED' ELSE status END
        WHERE id=$1 AND status IN ('QUEUED','RUNNING') AND NOT cancel_requested RETURNING status`, [id]);
      if (updated[1]) {
        const status = updated[0][0].status;
        if (status === 'CANCELLED') await this.settleUnits(manager, id, status, { code: 'CANCELLED_BEFORE_EXECUTION', message: 'Run cancelled before execution' });
        await manager.query(`INSERT INTO sec_modeling.events(run_id,type,payload)
          VALUES($1,'cancel_requested',$2)`, [id, { status }]);
      }
    });
    return this.run(id);
  }
  async reconcileTerminalUnits(): Promise<void> {
    await this.db.query(`UPDATE sec_modeling.work_units u SET status=r.status,updated_at=now(),
      payload=u.payload || jsonb_build_object('status',r.status,'terminalReason',
        jsonb_build_object('code',coalesce(r.error->>'code','RUN_' || r.status),
                          'message',coalesce(r.error->>'message','Reconciled with terminal run state')))
      FROM sec_modeling.runs r JOIN sec_modeling.jobs j ON j.id=r.job_id
      WHERE r.id=u.run_id AND r.status IN ('SUCCEEDED','FAILED','CANCELLED')
      AND r.config->>'batchTag' IS NOT DISTINCT FROM $1::text
      AND ($2::smallint[] IS NULL OR j.stage=ANY($2::smallint[]))
      AND u.status NOT IN ('SUCCEEDED','FAILED','CANCELLED','INTERRUPTED')`,
    [this.settings.secModelingWorkerBatchTag, this.workerStages]);
  }
  private async settleUnits(manager: EntityManager, id: string, status: string, result: any): Promise<void> {
    const payload = { status, terminalReason: {
      code: result.code || `RUN_${status}`, message: result.message || `Run finished with ${status}`,
    } };
    await manager.query(`UPDATE sec_modeling.work_units SET status=$2,payload=payload || $3::jsonb,updated_at=now()
      WHERE run_id=$1 AND status NOT IN ('SUCCEEDED','FAILED','CANCELLED','INTERRUPTED')`, [id, status, payload]);
  }
  async expired(): Promise<ModelingRun[]> {
    return this.db.query(`SELECT ${RUN_SELECT},r.execution_token AS "executionToken" FROM sec_modeling.runs r
      JOIN sec_modeling.jobs j ON j.id=r.job_id WHERE r.status='RUNNING' AND r.lease_until<now()
      AND r.config->>'batchTag' IS NOT DISTINCT FROM $1::text
      AND ($2::smallint[] IS NULL OR j.stage=ANY($2::smallint[]))`,
    [this.settings.secModelingWorkerBatchTag, this.workerStages]);
  }
}
