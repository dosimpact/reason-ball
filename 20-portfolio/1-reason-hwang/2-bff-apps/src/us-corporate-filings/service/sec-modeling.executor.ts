import { AppConfigService } from '../../shared/config.service';
import { Injectable, Logger, OnModuleDestroy, OnModuleInit } from '@nestjs/common';
import { SecModelingClient, ModelingEvent } from '../../lib/sec-modeling/sec-modeling.client';
import { ModelingRun, SecModelingStore } from './sec-modeling.store';

type RecoveryReason = 'lease_expired' | 'lease_lost' | 'heartbeat_failed' | 'cancel_requested'
  | 'worker_shutdown' | 'stream_inactive' | 'progress_timeout' | 'source_changed' | 'execution_failed';

@Injectable()
export class SecModelingExecutor implements OnModuleInit, OnModuleDestroy {
  private readonly logger = new Logger(SecModelingExecutor.name);
  private timer?: NodeJS.Timeout;
  private active?: AbortController;
  private ticking = false;
  private stopped = false;
  private terminalRepairPending = false;
  constructor(private readonly store: SecModelingStore, private readonly client: SecModelingClient, private readonly config: AppConfigService) {}
  onModuleInit(): void {
    if (!this.config.secModelingWorkerEnabled || !this.config.secModelingKey) return;
    this.terminalRepairPending = true;
    const intervalMs = this.config.secModelingWorkerLane === 'source' ? 250 : 2000;
    this.timer = setInterval(() => { void this.tick(); }, intervalMs);
    this.timer.unref();
  }
  onModuleDestroy(): void {
    this.stopped = true;
    clearInterval(this.timer);
    this.active?.abort('worker_shutdown');
  }
  async tick(): Promise<void> {
    if (this.ticking || this.stopped) return;
    this.ticking = true;
    try {
      if (this.terminalRepairPending) {
        await this.store.reconcileTerminalUnits();
        this.terminalRepairPending = false;
      }
      for (const run of await this.store.expired()) {
        if (this.stopped) return;
        await this.reconcile(run, 'lease_expired');
      }
      if (this.stopped) return;
      const run = await this.store.claim();
      if (run && !this.stopped) await this.execute(run);
    } catch {
      this.logger.warn({ event: 'sec_modeling_worker_tick_failed', message: 'SEC modeling worker will retry on its next tick' });
    }
    finally { this.ticking = false; }
  }
  private async execute(run: ModelingRun): Promise<void> {
    const abort = new AbortController();
    this.active = abort;
    let renewal: Promise<void> | undefined;
    let inactivityTimer: NodeJS.Timeout | undefined;
    let progressTimer: NodeJS.Timeout | undefined;
    const resetInactivity = () => {
      clearTimeout(inactivityTimer);
      if (abort.signal.aborted) return;
      inactivityTimer = setTimeout(() => abort.abort('stream_inactive'), this.config.secModelingStreamInactivityMs);
      inactivityTimer.unref();
    };
    const resetDeadlines = () => {
      resetInactivity();
      clearTimeout(progressTimer);
      if (abort.signal.aborted) return;
      progressTimer = setTimeout(() => abort.abort('progress_timeout'), this.config.secModelingStreamProgressTimeoutMs);
      progressTimer.unref();
    };
    const heartbeat = setInterval(() => {
      if (renewal || abort.signal.aborted) return;
      renewal = this.renew(run, abort).catch(() => abort.abort('heartbeat_failed')).finally(() => { renewal = undefined; });
    }, 15000);
    heartbeat.unref();
    let completed = false;
    let recoveryReason: RecoveryReason | undefined;
    try {
      const filing = await this.store.filing(run.cik, run.accessionNo, run.stage !== 2);
      if (filing.sourceHash !== run.sourceHash) abort.abort('source_changed');
      abort.signal.throwIfAborted();
      resetDeadlines();
      await this.client.execute(run.stage, {
        runId: run.id, executionToken: run.executionToken, cik: run.cik, accessionNo: run.accessionNo,
        sourceHtml: filing.sourceHtml, sourceHash: run.sourceHash, inputGenerationId: run.inputGenerationId,
        extractionModel: run.config.extractionModel, metadata: {
          companyName: filing.companyName, ticker: filing.ticker, formType: filing.formType,
          filingDate: filing.filingDate, reportDate: filing.reportDate, sourceUrl: filing.sourceUrl,
          acceptedAt: filing.acceptedAt, fileNumber: filing.fileNumber,
        },
      }, abort.signal, async (event: ModelingEvent) => {
        abort.signal.throwIfAborted();
        clearTimeout(inactivityTimer);
        clearTimeout(progressTimer);
        if (event.runId && event.runId !== run.id) throw new Error('Mismatched run event');
        if (completed) throw new Error('Unexpected event after completion');
        await this.store.progress(run, event);
        if (event.type === 'error') throw new Error(event.message || 'Modeling execution failed');
        if (event.type === 'completed') {
          if (!event.generationId) throw new Error('Completion without published generation');
          if (!await this.store.finish(run, 'SUCCEEDED', event)) {
            abort.abort('lease_lost');
            abort.signal.throwIfAborted();
          }
          completed = true;
        }
        resetDeadlines();
      }, resetInactivity);
      if (!completed) throw new Error('Progress stream ended without completion');
    } catch {
      recoveryReason = abort.signal.aborted ? abort.signal.reason : 'execution_failed';
    } finally {
      clearTimeout(inactivityTimer);
      clearTimeout(progressTimer);
      clearInterval(heartbeat);
      await renewal;
      this.active = undefined;
    }
    if (recoveryReason && !completed) await this.reconcile(run, recoveryReason);
  }
  private async renew(run: ModelingRun, abort: AbortController): Promise<void> {
    if (!await this.store.heartbeat(run.id, run.executionToken!)) { abort.abort('lease_lost'); return; }
    if (abort.signal.aborted) return;
    const current = await this.store.run(run.id);
    if (current.cancelRequested) abort.abort('cancel_requested');
  }
  private async reconcile(run: ModelingRun, reason: RecoveryReason): Promise<void> {
    const context = { event: 'sec_modeling_run_recovery', message: 'SEC modeling run recovery',
      runId: run.id, stage: run.stage, cik: run.cik,
      accessionNo: run.accessionNo, reason };
    let remoteStatus: string | undefined;
    let step = 'read_remote_status';
    try {
      let remote = await this.client.runStatus(run.id);
      remoteStatus = remote.status;
      if (remote.status !== 'SUCCEEDED') {
        // Fence the old execution before releasing its worker slot.
        step = 'fence_remote_run';
        await this.client.cancel(run.id, run.executionToken!);
        step = 'confirm_remote_status';
        remote = await this.client.runStatus(run.id);
        remoteStatus = remote.status;
      }
      if (remote.status === 'SUCCEEDED' && remote.generationId) {
        step = 'settle_local_run';
        const updated = await this.store.finish(run, 'SUCCEEDED', remote, true);
        this.logger.log({ ...context, remoteStatus, outcome: updated ? 'SUCCEEDED' : 'already_settled' });
      } else if (remote.status === 'CANCELLED' || remote.status === 'FAILED' || remote.status === 'UNKNOWN') {
        step = 'settle_local_run';
        const current = await this.store.run(run.id);
        const outcome = current.cancelRequested ? 'CANCELLED' : 'FAILED';
        const messages: Partial<Record<RecoveryReason, string>> = {
          stream_inactive: 'Modeling progress stream was inactive',
          progress_timeout: 'Modeling progress stream stopped reporting events',
          source_changed: 'Source changed after run was queued',
        };
        const terminalError = outcome === 'FAILED' ? await this.store.terminalError(run.id) : undefined;
        const code = terminalError?.code || 'INTERRUPTED';
        const message = terminalError?.message || messages[reason] || 'Modeling execution interrupted';
        const updated = await this.store.finish(run, outcome, { code, message }, true);
        this.logger.log({ ...context, remoteStatus, outcome: updated ? outcome : 'already_settled' });
      } else {
        this.logger.warn({ ...context, remoteStatus, outcome: 'deferred' });
      }
    } catch {
      this.logger.warn({ ...context, remoteStatus, step, outcome: 'retry_after_lease' });
    }
  }
}
