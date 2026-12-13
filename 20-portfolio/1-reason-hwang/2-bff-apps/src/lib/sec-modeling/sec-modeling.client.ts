import { AppConfigService } from '../../shared/config.service';
import { HttpException, Injectable, ServiceUnavailableException } from '@nestjs/common';

import {
  FilingIdentity, filingPublications, filingStatus, ModelingEvent, modelingCancel, modelingEvent,
  modelingResults, modelingRunStatus, parseModelingJson,
} from './sec-modeling.responses';

export type { ModelingEvent } from './sec-modeling.responses';

const MODELING_PATH = '/internal/sec-modeling';

/** Internal service credentials never appear in browser responses or persisted config. */
@Injectable()
export class SecModelingClient {
  constructor(private readonly config: AppConfigService) {}
  private get base(): string { return this.config.secModelingUrl.replace(/\/$/, ''); }
  private headers(): Record<string, string> {
    const key = this.config.secModelingKey;
    if (!key) throw new ServiceUnavailableException('SEC_MODELING_KEY is not configured');
    return { 'Content-Type': 'application/json', 'X-SEC-Modeling-Key': key };
  }
  async status(cik: string, accessionNo: string) {
    return filingStatus(await this.request(`${MODELING_PATH}/filings/${cik}/${accessionNo}/status`));
  }
  async statuses(filings: FilingIdentity[]) {
    return filingPublications(await this.request(`${MODELING_PATH}/filings/status`, { filings }), filings);
  }
  async publications() {
    return filingPublications(await this.request(`${MODELING_PATH}/filings/publications`));
  }
  async runStatus(runId: string) {
    return modelingRunStatus(await this.request(`${MODELING_PATH}/runs/${runId}`), runId);
  }
  async cancel(runId: string, executionToken: string) {
    modelingCancel(await this.request(`${MODELING_PATH}/runs/${runId}/cancel`, { executionToken }));
  }
  async results(cik: string, accessionNo: string, stage: number, limit: number, offset: number) {
    const path = `${MODELING_PATH}/filings/${cik}/${accessionNo}/results/${stage}?limit=${limit}&offset=${offset}`;
    return modelingResults(await this.request(path), stage, limit, offset);
  }
  async request(path: string, body?: unknown): Promise<unknown> {
    const response = await fetch(this.base + path, {
      method: body === undefined ? 'GET' : 'POST', headers: this.headers(),
      body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(30000),
    });
    if (!response.ok) {
      if ([400, 404, 409, 422].includes(response.status)) {
        throw new HttpException('Modeling request was rejected', response.status === 422 ? 400 : response.status);
      }
      throw new ServiceUnavailableException(`Modeling service returned ${response.status}`);
    }
    return parseModelingJson(await response.text());
  }
  async execute(
    stage: number, body: { runId: string; [key: string]: unknown }, signal: AbortSignal,
    onEvent: (event: ModelingEvent) => Promise<void>, onActivity?: () => void,
  ): Promise<void> {
    const response = await fetch(`${this.base}${MODELING_PATH}/model-${stage}/runs`, {
      method: 'POST', headers: this.headers(), body: JSON.stringify(body), signal,
    });
    if (!response.ok || !response.body) throw new Error(`Modeling service returned ${response.status}`);
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    const dispatch = async (line: string) => {
      if (!line.trim()) {
        // Python emits a blank NDJSON line during long-running model calls.
        onActivity?.();
        return;
      }
      const event = modelingEvent(parseModelingJson(line), body.runId);
      onActivity?.();
      await onEvent(event);
    };
    try {
      onActivity?.();
      while (true) {
        const { value, done } = await reader.read();
        buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
        if (buffer.length > 2_000_000) throw new Error('Modeling progress frame exceeds limit');
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';
        for (const line of lines) await dispatch(line);
        if (done) {
          if (buffer.trim()) await dispatch(buffer);
          break;
        }
      }
    } finally { await reader.cancel().catch(() => undefined); reader.releaseLock(); }
  }
}
