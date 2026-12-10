import { BadGatewayException } from '@nestjs/common';

export interface FilingIdentity {
  cik: string;
  accessionNo: string;
}

export interface ModelingGeneration {
  generationId: string;
  sourceHash: string;
  inputGenerationId?: string | null;
  [key: string]: unknown;
}

export type ModelingStages = Partial<Record<'1' | '2' | '3', ModelingGeneration>>;

export interface FilingPublication extends FilingIdentity {
  stages: ModelingStages;
}

interface ModelingOutcome {
  generationId?: string;
  counts?: Record<string, number>;
  message?: string;
  code?: string;
}

export interface ModelingEvent extends ModelingOutcome {
  type: 'progress' | 'completed' | 'error';
  runId: string;
  workUnitId?: string;
  status?: string;
  completed?: number;
  total?: number;
  [key: string]: unknown;
}

export interface ModelingRunStatus extends ModelingOutcome {
  status: 'UNKNOWN' | 'RUNNING' | 'SUCCEEDED' | 'FAILED' | 'CANCELLED';
}

function invalidResponse(): never {
  throw new BadGatewayException('Invalid response from modeling service');
}

export function parseModelingJson(json: string): unknown {
  try {
    return JSON.parse(json);
  } catch {
    return invalidResponse();
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function nonemptyString(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0;
}

function isCount(value: unknown): boolean {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}

function isStages(value: unknown): value is ModelingStages {
  return isRecord(value) && Object.entries(value).every(([stage, generation]) =>
    ['1', '2', '3'].includes(stage) && isRecord(generation) &&
    nonemptyString(generation.generationId) && typeof generation.sourceHash === 'string' &&
    (generation.inputGenerationId == null || typeof generation.inputGenerationId === 'string'));
}

export function filingStatus(value: unknown): { stages: ModelingStages } {
  if (!isRecord(value) || !isStages(value.stages)) return invalidResponse();
  return { ...value, stages: value.stages };
}

function isFilingPublication(value: unknown): value is FilingPublication {
  return isRecord(value) && typeof value.cik === 'string' && /^\d{10}$/.test(value.cik) &&
    typeof value.accessionNo === 'string' && /^\d{10}-\d{2}-\d{6}$/.test(value.accessionNo) &&
    isStages(value.stages);
}

export function filingKey({ cik, accessionNo }: FilingIdentity): string {
  return `${cik}:${accessionNo}`;
}

export function filingPublications(value: unknown, expected?: FilingIdentity[]): FilingPublication[] {
  if (!isRecord(value) || !Array.isArray(value.items) || !value.items.every(isFilingPublication)) {
    return invalidResponse();
  }
  const items = value.items;
  const keys = new Set(items.map(filingKey));
  if (keys.size !== items.length ||
      (expected && (keys.size !== expected.length || expected.some(filing => !keys.has(filingKey(filing)))))) {
    return invalidResponse();
  }
  return items;
}

function hasOutcomeFields(value: Record<string, unknown>): value is Record<string, unknown> & ModelingOutcome {
  return (value.generationId === undefined || nonemptyString(value.generationId)) &&
    (value.message === undefined || typeof value.message === 'string') &&
    (value.code === undefined || typeof value.code === 'string') &&
    (value.counts === undefined || (isRecord(value.counts) && Object.values(value.counts).every(isCount)));
}

export function modelingRunStatus(value: unknown, runId: string): ModelingRunStatus {
  if (!isRecord(value) || !hasOutcomeFields(value) || !(
    value.status === 'UNKNOWN' || value.status === 'RUNNING' || value.status === 'SUCCEEDED' ||
    value.status === 'FAILED' || value.status === 'CANCELLED'
  ) || (value.id !== undefined && value.id !== runId) ||
    (value.status === 'SUCCEEDED' && !value.generationId)) return invalidResponse();
  return { ...value, status: value.status };
}

export function modelingEvent(value: unknown, runId: string): ModelingEvent {
  if (!isRecord(value) || !hasOutcomeFields(value) || value.runId !== runId ||
    !(value.type === 'progress' || value.type === 'completed' || value.type === 'error') ||
    (value.type === 'completed' && (!value.generationId || (value.status !== undefined && value.status !== 'SUCCEEDED'))) ||
    (value.workUnitId !== undefined && (value.type !== 'progress' || !nonemptyString(value.workUnitId))) ||
    (value.completed !== undefined && !isCount(value.completed)) ||
    (value.total !== undefined && !isCount(value.total)) ||
    (value.status !== undefined && !(typeof value.status === 'string' &&
      ['QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED'].includes(value.status)))) return invalidResponse();
  return value as ModelingEvent;
}

export function modelingCancel(value: unknown): void {
  if (!isRecord(value) || value.accepted !== true) invalidResponse();
}

export function modelingResults(value: unknown, stage: number, limit: number, offset: number) {
  if (!isRecord(value) || value.stage !== stage || value.limit !== limit || value.offset !== offset ||
    !(value.generationId === null || nonemptyString(value.generationId)) ||
    !Array.isArray(value.items) || !value.items.every(isRecord) || !isCount(value.total)) {
    return invalidResponse();
  }
  return value;
}
