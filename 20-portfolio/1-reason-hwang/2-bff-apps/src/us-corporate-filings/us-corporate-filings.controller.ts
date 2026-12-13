import type { Response } from 'express';
import { Body, Controller, Get, Headers, HttpCode, HttpException, Param, Res, Post, Query, UseGuards } from '@nestjs/common';
import { ApiAcceptedResponse, ApiServiceUnavailableResponse, ApiBadRequestResponse, ApiConflictResponse, ApiNotFoundResponse, ApiParam, ApiBody, ApiCreatedResponse, ApiOkResponse, ApiOperation, ApiProduces, ApiQuery, ApiTags } from '@nestjs/swagger';
import { CompanyService } from './service/company.service';
import { FilingService } from './service/filing.service';
import { SecDailyIndexService } from './service/sec-daily-index.service';
import { FilingBackfillService } from './service/filing-backfill.service';
import { CompaniesQueryPipe, CompaniesQueryInput, CompaniesListResponseDto, CompanySyncJobResponseDto } from './entity/company.dto';
import { BackfillBodyDto, BackfillBodyPipe, BackfillInput, SelectedBackfillBodyDto, SelectedBackfillPipe, SelectedBackfillInput, FilingsQueryPipe, FilingsQueryInput, ReportProgress, FilingContentParamsPipe, FilingContentParams } from './entity/filing.dto';

import { LocalRouteGuard } from '../shared/local-route.guard';

@ApiTags('SEC Collector')
@Controller()
export class UsCorporateFilingsController {
  constructor(
    private readonly companies: CompanyService,
    private readonly filings: FilingService,
    private readonly backfill: FilingBackfillService,
    private readonly dailyIndex: SecDailyIndexService,
  ) { }

  @UseGuards(LocalRouteGuard)
  @Post('daily-index-sync')
  @HttpCode(202)
  @ApiOperation({ summary: 'SEC 일별 인덱스 증분 수집 실행' })
  @ApiAcceptedResponse({ schema: { type: 'object', required: ['accepted'], properties: { accepted: { type: 'boolean', description: '이미 실행 중이면 false' } } } })
  @ApiServiceUnavailableResponse({ description: '수집 시작일 설정 필요' })
  startDailyIndexSync() { return this.dailyIndex.trigger(); }

  @UseGuards(LocalRouteGuard)
  @Get('daily-index-sync')
  @ApiOperation({ summary: 'SEC 일별 인덱스 수집 상태와 최근 30개 시도' })
  @ApiOkResponse({ description: 'enabled, startDate, intervalMinutes, running, currentIndexDate, nextIndexDate, lastError, recentRuns' })
  getDailyIndexStatus() { return this.dailyIndex.getStatus(); }

  @Post('company-sync-jobs')
  @ApiOperation({ summary: '회사 정보 동기화' })
  @ApiCreatedResponse({ type: CompanySyncJobResponseDto })
  async createCompanySyncJob(@Headers('x-request-id') requestId?: string) {
    const correlationId = requestId?.trim() || `company-${Date.now()}`;
    return {
      job: 'companies:sync', correlationId, requestedAt: new Date().toISOString(),
      ...await this.companies.syncCompanies({ correlationId })
    };
  }

  @Post('companies/:ticker/ensure')
  @HttpCode(200)
  @ApiOperation({ summary: '선택 티커 한 곳의 SEC 기업 식별자 준비' })
  @ApiParam({ name: 'ticker', example: 'AAPL' })
  @ApiOkResponse({ schema: { type: 'object', required: ['cik', 'ticker'], properties: {
    cik: { type: 'string', example: '0000320193' }, ticker: { type: 'string', example: 'AAPL' },
  } } })
  @ApiNotFoundResponse({ description: 'SEC 기업 목록에 없는 티커' })
  @ApiConflictResponse({ description: '복수 법인 또는 다른 티커와 CIK 충돌' })
  ensureCompany(@Param('ticker') ticker: string) {
    return this.companies.ensureCompany(ticker);
  }

  @Get('companies')
  @ApiOperation({ summary: '회사 목록 조회', description: 'DB ticker가 비어 있지 않은 회사만 조회. 집계에도 동일 조건 적용.' })
  @ApiQuery({ name: 'page', required: false, example: 1 })
  @ApiQuery({ name: 'pageSize', required: false, example: 50, description: '최대 100000' })
  @ApiQuery({ name: 'limit', required: false, description: 'pageSize 호환 별칭' })
  @ApiQuery({ name: 'cik', required: false })
  @ApiQuery({ name: 'ticker', required: false })
  @ApiQuery({ name: 'q', required: false })
  @ApiOkResponse({ type: CompaniesListResponseDto })
  async listCompanies(@Query(CompaniesQueryPipe) input: CompaniesQueryInput) {
    return this.companies.listCompanies(input);
  }

  @UseGuards(LocalRouteGuard)
  @Get('overview')
  @ApiOperation({ summary: '전체 기업 및 공시 원문 집계' })
  @ApiOkResponse({
    schema: {
      type: 'object',
      required: ['companies', 'tickerCompanies', 'totalFilings', 'contentFilings', 'collectorFilings', 'forms', 'retrievedAt'],
      properties: {
        companies: { type: 'integer' },
        tickerCompanies: { type: 'integer' },
        totalFilings: { type: 'integer' },
        contentFilings: { type: 'integer' },
        collectorFilings: {
          type: 'object',
          description: '티커 보유 기업의 수집 대상 양식에 대한 메타데이터 및 저장 원문 집계',
          required: ['total', 'content', 'formTypes'],
          properties: {
            total: { type: 'integer' },
            content: { type: 'integer' },
            formTypes: { type: 'array', items: { type: 'string' } },
          },
        },
        forms: { type: 'array', items: { type: 'object', properties: { formType: { type: 'string' }, total: { type: 'integer' }, content: { type: 'integer' } } } },
        retrievedAt: { type: 'string', format: 'date-time' },
      },
    },
  })
  getOverview() { return this.filings.getOverview(); }

  @Get('filings')
  @ApiOperation({ summary: '기업 공시 조회', description: '기본값은 ticker가 있는 회사. 특정 CIK와 includeFormerRegistrants=true로 이전 법인 공시 포함 가능. includeContent=true일 때 직렬화한 JSON 응답은 최대 64 MiB.' })
  @ApiQuery({ name: 'page', required: false, example: 1 })
  @ApiQuery({ name: 'pageSize', required: false, example: 50, description: '최대 500' })
  @ApiQuery({ name: 'limit', required: false, description: 'pageSize 호환 별칭' })
  @ApiQuery({ name: 'cik', required: false })
  @ApiQuery({ name: 'ticker', required: false })
  @ApiQuery({ name: 'since', required: false })
  @ApiQuery({ name: 'until', required: false })
  @ApiQuery({ name: 'hasContent', required: false, type: Boolean })
  @ApiQuery({ name: 'formType', required: false })
  @ApiQuery({ name: 'parserStatus', required: false })
  @ApiQuery({ name: 'status', required: false, enum: ['pending', 'downloaded', 'failed'] })
  @ApiQuery({ name: 'includeAmendments', required: false, type: Boolean, description: '기본 true: 원본과 수정본을 연결. 자동 병합하지 않음.' })
  @ApiQuery({ name: 'includeContent', required: false, type: Boolean })
  @ApiQuery({ name: 'includeFormerRegistrants', required: false, type: Boolean, description: '기본 false. true이면 명시적 cik 필수; 현재 ticker 없는 이전 법인 포함.' })
  listFilings(@Query(FilingsQueryPipe) input: FilingsQueryInput) {
    return this.filings.listFilings(input);
  }

  @Get('filings/:cik/:accessionNo/content')
  @ApiOperation({ summary: '공시 원문 직접 조회', description: 'DB에 저장된 단일 원문을 JSON 포장 없이 반환. 수정본 병합이나 SEC 실시간 요청 없음.' })
  @ApiParam({ name: 'cik', example: '0000320193' })
  @ApiParam({ name: 'accessionNo', example: '0000320193-25-000079' })
  @ApiProduces('text/html', 'application/xhtml+xml', 'application/xml', 'text/xml', 'text/plain')
  @ApiOkResponse({ description: '저장된 UTF-8 원문', schema: { type: 'string' } })
  @ApiBadRequestResponse({ description: '잘못된 CIK 또는 접수번호' })
  @ApiNotFoundResponse({ description: '해당 공시 없음' })
  @ApiConflictResponse({ description: '원문 다운로드 미완료' })
  async getFilingContent(@Param(FilingContentParamsPipe) input: FilingContentParams, @Res() response: Response) {
    const document = await this.filings.getContent(input.cik, input.accessionNo);
    response.set({
      'Content-Type': document.contentType,
      'Content-Disposition': 'inline',
      'X-Content-Type-Options': 'nosniff',
      'Content-Security-Policy': "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'",
    }).send(document.content);
  }

  @UseGuards(LocalRouteGuard)
  @Post('filings/:cik/:accessionNo/download-jobs')
  @HttpCode(200)
  @ApiOperation({ summary: '단일 공시 원문 수집 (SSE)', description: '이미 저장된 공시 메타데이터에서 CIK와 접수번호가 일치하는 원문 하나만 다운로드합니다. 실패 상태는 재시도합니다.' })
  @ApiProduces('text/event-stream')
  @ApiOkResponse({ description: 'started → progress → completed 또는 error 이벤트 스트림' })
  @ApiBadRequestResponse({ description: '잘못된 CIK 또는 접수번호' })
  @ApiNotFoundResponse({ description: '공시 메타데이터 없음' })
  downloadSingleFiling(@Param(FilingContentParamsPipe) input: FilingContentParams, @Res() response: Response) {
    return this.streamBackfill(response, report => this.backfill.downloadFiling(input.cik, input.accessionNo, report));
  }

  @Post('company-filing-sync-jobs')
  @ApiOperation({ summary: '특정 기업 공시 백필 (SSE)', description: '메타데이터 수집 후 원문 다운로드. downloadDocuments=false로 원문 생략.' })
  @HttpCode(200)
  @ApiBadRequestResponse({ description: '입력 검증 실패' })
  @ApiProduces('text/event-stream')
  @ApiOkResponse({ description: 'started → progress → completed 또는 error 이벤트 스트림' })
  @ApiBody({ type: SelectedBackfillBodyDto })
  createFilingSyncJob(@Body(SelectedBackfillPipe) input: SelectedBackfillInput, @Res() response: Response) {
    return this.streamBackfill(response, report => this.backfill.backfillCompanies(input, report));
  }

  @Post('all-company-filing-sync-jobs')
  @ApiOperation({ summary: '티커가 있는 전체 기업 공시 백필 (SSE)', description: '실행 시작 시 DB ticker가 비어 있지 않은 기업만 메타데이터·원문 수집. 회사 동기화를 먼저 실행.' })
  @HttpCode(200)
  @ApiBadRequestResponse({ description: '입력 검증 실패' })
  @ApiProduces('text/event-stream')
  @ApiOkResponse({ description: 'archive → metadata → documents 진행 상황과 최종 결과' })
  @ApiBody({ type: BackfillBodyDto, required: false })
  createFilingBackfillJob(@Body(BackfillBodyPipe) input: BackfillInput, @Res() response: Response) {
    return this.streamBackfill(response, report => this.backfill.backfillAll(input, report));
  }

  private async streamBackfill(response: Response, work: (report: ReportProgress) => Promise<unknown>) {
    response.status(200).set({
      'Content-Type': 'text/event-stream; charset=utf-8',
      'Cache-Control': 'no-cache',
      'Connection': 'keep-alive',
      'X-Accel-Buffering': 'no',
    });
    response.flushHeaders();
    const send = (event: string, data: unknown) => {
      if (response.destroyed) throw new Error('Client disconnected; rerun backfill to resume.');
      response.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
    };
    const heartbeat = setInterval(() => {
      if (!response.destroyed) response.write(': heartbeat\n\n');
    }, 15_000);
    try {
      send('started', { startedAt: new Date().toISOString() });
      const result = await work(progress => send('progress', progress));
      send('completed', result);
    } catch (error) {
      if (!response.destroyed) send('error', {
        message: error instanceof Error ? error.message : 'Backfill failed',
        statusCode: error instanceof HttpException ? error.getStatus() : 500,
      });
    } finally {
      clearInterval(heartbeat);
      response.end();
    }
  }
}
