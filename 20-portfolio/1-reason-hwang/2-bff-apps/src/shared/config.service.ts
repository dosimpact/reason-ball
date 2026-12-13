import { Injectable } from '@nestjs/common';
import * as dotenv from 'dotenv';
import * as path from 'node:path';
import { hasDateFormat, hasDateValue } from '../lib/sec/sec.utils';


dotenv.config();

@Injectable()
export class AppConfigService {
  private readonly settings = readEnvironment(process.env);

  get secModelingUrl() { return this.settings.secModelingUrl; }
  get secModelingKey() { return this.settings.secModelingKey; }
  get secModelingWorkerEnabled() { return this.settings.secModelingWorkerEnabled; }
  get secModelingStreamInactivityMs() { return this.settings.secModelingStreamInactivityMs; }
  get secModelingStreamProgressTimeoutMs() { return this.settings.secModelingStreamProgressTimeoutMs; }
  get secModelingWorkerBatchTag() { return this.settings.secModelingWorkerBatchTag; }
  get secModelingWorkerLane() { return this.settings.secModelingWorkerLane; }
  get secModelingSourceMaxActive() { return this.settings.secModelingSourceMaxActive; }
  get secModelingStage2MaxActive() { return this.settings.secModelingStage2MaxActive; }
  get localDevToolsEnabled() { return this.settings.localDevToolsEnabled; }
  get appEnv() { return this.settings.appEnv; }
  get logDir() { return this.settings.logDir; }
  get logLevel() { return this.settings.logLevel; }
  get appHost() { return this.settings.appHost; }
  get corsAllowedOrigins() { return this.settings.corsAllowedOrigins; }
  get appPort() { return this.settings.appPort; }
  get databaseUrl() { return this.settings.databaseUrl; }
  get postgresHost() { return this.settings.postgresHost; }
  get postgresPort() { return this.settings.postgresPort; }
  get postgresUser() { return this.settings.postgresUser; }
  get postgresPassword() { return this.settings.postgresPassword; }
  get postgresDb() { return this.settings.postgresDb; }
  get dartApiKey() { return this.settings.dartApiKey; }
  get secUserAgent() { return this.settings.secUserAgent; }
  get secDailyIndexStartDate() { return this.settings.secDailyIndexStartDate; }
  get secDailyIndexIntervalMinutes() { return this.settings.secDailyIndexIntervalMinutes; }
  get secRateLimitRps() { return this.settings.secRateLimitRps; }
  get secRetryCount() { return this.settings.secRetryCount; }
  get secDocumentMaxBytes() { return this.settings.secDocumentMaxBytes; }
  get secBulkSubmissionsUrl() { return this.settings.secBulkSubmissionsUrl; }
  get secBackfillBatchSize() { return this.settings.secBackfillBatchSize; }
  get staticCacheDir() { return this.settings.staticCacheDir; }
  get secBulkArchivePath() { return this.settings.secBulkArchivePath; }
  get swaggerEnabled() { return this.settings.swaggerEnabled; }
}

export function readEnvironment(env: NodeJS.ProcessEnv, cwd = process.cwd()) {
  const integer = (key: string, fallback: number, min: number, max = Number.MAX_SAFE_INTEGER) => {
    const raw = env[key];
    if (raw === undefined || raw === '') return fallback;
    const value = Number(raw);
    if (!/^\d+$/.test(raw) || !Number.isSafeInteger(value) || value < min || value > max) {
      throw new Error(`${key} must be an integer between ${min} and ${max}.`);
    }
    return value;
  };
  const positiveNumber = (key: string, fallback: number) => {
    const raw = env[key];
    if (raw === undefined || raw === '') return fallback;
    const value = Number(raw);
    if (!raw.trim() || !Number.isFinite(value) || value <= 0) {
      throw new Error(`${key} must be a positive number.`);
    }
    return value;
  };
  const url = (key: string, fallback: string, protocols: string[], optional = false) => {
    const value = (env[key] ?? fallback).trim();
    if (optional && !value) return '';
    try {
      const parsed = new URL(value);
      if (!protocols.includes(parsed.protocol) || !parsed.hostname) throw new Error();
    } catch {
      // Never include credentials or the supplied URL in configuration errors.
      throw new Error(`${key} must be a valid ${protocols.join('/')} URL.`);
    }
    return value;
  };
  const modelingWorker = env.SEC_MODELING_WORKER_ENABLED ?? 'true';
  if (!['true', 'false'].includes(modelingWorker)) throw new Error('SEC_MODELING_WORKER_ENABLED must be true or false.');
  const modelingBatchTag = env.SEC_MODELING_WORKER_BATCH_TAG?.trim() || null;
  if (modelingBatchTag && !/^[a-z0-9][a-z0-9-]{0,63}$/.test(modelingBatchTag)) {
    throw new Error('SEC_MODELING_WORKER_BATCH_TAG must be 1 to 64 lowercase letters, digits, or hyphens.');
  }
  const modelingWorkerLane = env.SEC_MODELING_WORKER_LANE?.trim() || null;
  if (modelingWorkerLane && (!modelingBatchTag || !['source', 'analysis', 'stage-2', 'stage-3'].includes(modelingWorkerLane))) {
    throw new Error('SEC_MODELING_WORKER_LANE must be source, analysis, stage-2, or stage-3 and requires a batch tag.');
  }
  const modelingSourceMaxActive = integer('SEC_MODELING_SOURCE_MAX_ACTIVE', 1, 1, 4);
  if (modelingSourceMaxActive > 1 && modelingWorkerLane !== 'source') {
    throw new Error('SEC_MODELING_SOURCE_MAX_ACTIVE above 1 requires the source lane.');
  }
  const modelingStage2MaxActive = integer('SEC_MODELING_STAGE2_MAX_ACTIVE', 1, 1, 2);
  if (modelingStage2MaxActive > 1 && modelingWorkerLane !== 'stage-2') {
    throw new Error('SEC_MODELING_STAGE2_MAX_ACTIVE above 1 requires the stage-2 lane.');
  }
  const secDailyIndexStartDate = (env.SEC_DAILY_INDEX_START_DATE ?? '').trim();
  if (secDailyIndexStartDate && (!hasDateFormat(secDailyIndexStartDate) || !hasDateValue(secDailyIndexStartDate) || secDailyIndexStartDate < '1994-07-01')) {
    throw new Error('SEC_DAILY_INDEX_START_DATE must be an ISO date on or after 1994-07-01.');
  }
  const secDailyIndexIntervalMinutes = integer('SEC_DAILY_INDEX_INTERVAL_MINUTES', 0, 0, 1440);
  if (secDailyIndexIntervalMinutes && !secDailyIndexStartDate) {
    throw new Error('SEC_DAILY_INDEX_INTERVAL_MINUTES requires SEC_DAILY_INDEX_START_DATE.');
  }
  const swagger = env.SWAGGER_ENABLED ?? 'true';
  if (!['true', 'false'].includes(swagger)) throw new Error('SWAGGER_ENABLED must be true or false.');
  const staticCacheDir = path.resolve(cwd, env.STATIC_CACHE_DIR ?? './data');
  const rawEnv = env.APP_ENV ?? env.NODE_ENV ?? 'local';
  const environments: Record<string, 'local' | 'stage' | 'prod'> = {
    local: 'local', development: 'local', test: 'local', stage: 'stage', staging: 'stage', prod: 'prod', production: 'prod',
  };
  const appEnv = environments[rawEnv];
  if (!appEnv) throw new Error('APP_ENV must be local, stage or prod.');
  const corsAllowedOrigins = (env.CORS_ALLOWED_ORIGINS ?? '').split(',').map(origin => origin.trim()).filter(Boolean);
  for (const origin of corsAllowedOrigins) {
    try {
      const parsed = new URL(origin);
      if (!['http:', 'https:'].includes(parsed.protocol) || origin !== parsed.origin) throw new Error();
    } catch {
      throw new Error('CORS_ALLOWED_ORIGINS must be a comma-separated list of exact HTTP(S) origins.');
    }
  }
  const logLevel = env.LOG_LEVEL ?? (appEnv === 'local' ? 'debug' : 'info');
  if (!['error', 'warn', 'info', 'http', 'verbose', 'debug', 'silly'].includes(logLevel)) throw new Error('Invalid LOG_LEVEL.');
  return Object.freeze({
    appEnv, localDevToolsEnabled: appEnv === 'local' && env.NODE_ENV !== 'production', logLevel, secDailyIndexStartDate, secDailyIndexIntervalMinutes,
    secModelingUrl: url('SEC_MODELING_URL', 'http://127.0.0.1:2981', ['http:', 'https:']),
    secModelingKey: env.SEC_MODELING_KEY ?? '',
    secModelingWorkerEnabled: modelingWorker === 'true',
    secModelingStreamInactivityMs: integer('SEC_MODELING_STREAM_INACTIVITY_MS', 120000, 1, 2147483647),
    secModelingStreamProgressTimeoutMs: integer('SEC_MODELING_STREAM_PROGRESS_TIMEOUT_MS', 1800000, 1, 2147483647),
    secModelingWorkerBatchTag: modelingBatchTag,
    secModelingWorkerLane: modelingWorkerLane,
    secModelingSourceMaxActive: modelingSourceMaxActive,
    secModelingStage2MaxActive: modelingStage2MaxActive,
    logDir: path.resolve(cwd, env.LOG_DIR ?? './data/logs'),
    appHost: env.APP_HOST ?? '0.0.0.0',
    corsAllowedOrigins,
    appPort: env.PORT !== undefined ? integer('PORT', 2801, 0, 65535) : integer('APP_PORT', 2801, 0, 65535),
    databaseUrl: url('DATABASE_URL', '', ['postgres:', 'postgresql:'], true),
    postgresHost: env.POSTGRES_HOST ?? 'localhost',
    postgresPort: integer('POSTGRES_PORT', 5433, 1, 65535),
    postgresUser: env.POSTGRES_USER ?? 'postgres',
    postgresPassword: env.POSTGRES_PASSWORD ?? 'postgres',
    postgresDb: env.POSTGRES_DB ?? 'sec_collector',
    dartApiKey: (env.API_K_DART ?? '').trim(),
    secUserAgent: env.SEC_USER_AGENT ?? 'reason-hwang-bff/0.1 (your-email@example.com)',
    secRateLimitRps: positiveNumber('SEC_RATE_LIMIT_RPS', 4),
    secRetryCount: integer('SEC_RETRY_COUNT', 3, 0),
    secDocumentMaxBytes: integer('SEC_DOCUMENT_MAX_BYTES', 32 * 1024 * 1024, 1),
    secBulkSubmissionsUrl: url('SEC_BULK_SUBMISSIONS_URL', 'https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip', ['http:', 'https:']),
    secBackfillBatchSize: integer('SEC_BACKFILL_BATCH_SIZE', 500, 1),
    staticCacheDir,
    secBulkArchivePath: path.resolve(staticCacheDir, 'sec-cache', 'submissions.zip'),
    swaggerEnabled: swagger === 'true',
  });
}

export const appConfig = new AppConfigService();
