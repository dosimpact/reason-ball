import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { BadRequestException, PipeTransform } from '@nestjs/common';
import { readCompanyPageNumber, readOptionalCik, readOptionalTicker, readOptionalText } from './request-validation';
export const MAX_COMPANY_PAGE_SIZE = 100_000;
export class CompanyFormCountDto {
  @ApiProperty({ example: '10-K' })
  formType!: string;

  @ApiProperty({ type: Number, minimum: 0, example: 21 })
  count!: number;
}

export class CompanyFilingCountsDto {
  @ApiProperty({ type: Number, minimum: 0, description: 'CIK 기준 DB에 저장된 전체 공시 메타데이터 수. 원문 수집 완료 건수가 아님.', example: 275 })
  total!: number;

  @ApiProperty({ type: () => [CompanyFormCountDto], description: '모든 저장 formType별 건수. 수정본은 별도 집계.' })
  byFormType!: CompanyFormCountDto[];
}

export class CompanyCollectorFilingsDto {
  @ApiProperty({ type: Number, minimum: 0, description: '해당 기업의 수집 대상 양식 공시 메타데이터 수.', example: 275 })
  total!: number;

  @ApiProperty({ type: Number, minimum: 0, description: '수집 대상 공시 중 비어 있지 않은 원문이 저장된 건수.', example: 200 })
  content!: number;
}

export class CompanyDto {
  @ApiProperty({ type: () => CompanyFilingCountsDto })
  filingCounts!: CompanyFilingCountsDto;

  @ApiProperty({ type: () => CompanyCollectorFilingsDto })
  collectorFilings!: CompanyCollectorFilingsDto;

  @ApiProperty({ type: String, description: 'SEC 회사 고유 식별자(CIK). 10자리 문자열로 정규화됩니다.', example: '0000320193' })
  cik!: string;

  @ApiPropertyOptional({ type: String, description: '거래소 티커 심볼. 비상장 또는 원본 누락 시 null입니다.', example: 'AAPL', nullable: true })
  ticker!: string | null;

  @ApiProperty({ type: String, description: 'SEC 원본 기준 회사명입니다.', example: 'Apple Inc.' })
  name!: string;

  @ApiPropertyOptional({ type: Number, description: 'SIC 산업 분류 코드입니다.', example: 3571, nullable: true })
  sic!: number | null;

  @ApiProperty({ type: String, format: 'date-time', description: '레코드 마지막 갱신 시각입니다.', example: '2026-04-15T12:00:00.000Z' })
  updatedAt!: Date;
}

export class CompanySyncJobResponseDto {
  @ApiProperty({ type: String, enum: ['companies:sync'], example: 'companies:sync' })
  job!: 'companies:sync';

  @ApiProperty({ type: String, description: '응답 헤더 x-request-id와 같은 작업 상관관계 ID입니다.', example: 'req_abc123' })
  correlationId!: string;

  @ApiProperty({ type: String, format: 'date-time', example: '2026-04-15T12:00:00.000Z' })
  requestedAt!: string;

  @ApiProperty({ type: Number, description: '동기화된 회사 수입니다.', example: 10234 })
  syncedCount!: number;
}

export class CompaniesPaginationDto {
  @ApiProperty({ example: 1 })
  page!: number;

  @ApiProperty({ example: 20 })
  pageSize!: number;

  @ApiProperty({ example: 101 })
  totalItems!: number;

  @ApiProperty({ example: 6 })
  totalPages!: number;

  @ApiProperty({ example: true })
  hasNextPage!: boolean;
}

export class CompaniesListResponseDto {
  @ApiProperty({ type: () => CompaniesPaginationDto })
  pagination!: CompaniesPaginationDto;

  @ApiProperty({ type: () => [CompanyDto] })
  items!: CompanyDto[];
}

export class CompaniesQueryPipe implements PipeTransform {
  transform(raw: unknown) {
    const query = (raw ?? {}) as Record<string, unknown>;

    const page = readCompanyPageNumber(query.page, 'page', 1);
    const pageSize = Math.min(
      readCompanyPageNumber(query.pageSize ?? query.limit, 'pageSize', 50),
      MAX_COMPANY_PAGE_SIZE,
    );
    if (!Number.isSafeInteger((page - 1) * pageSize)) {
      throw new BadRequestException('Pagination offset is too large.');
    }
    const cik = readOptionalCik(query.cik, 'cik');
    const ticker = readOptionalTicker(query.ticker, 'ticker');
    const q = readOptionalText(query.q, 'q');

    return { page, pageSize, cik, ticker, q };
  }
}
export type CompaniesQueryInput = ReturnType<CompaniesQueryPipe['transform']>;

export type JobCorrelationOptions = { correlationId?: string };
