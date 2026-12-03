import { Column, Entity, PrimaryColumn } from 'typeorm';

export type SecDailyIndexStatus = 'RUNNING' | 'SUCCEEDED' | 'FAILED';

export interface SecDailyIndexCounts {
  matchedFilings: number;
  collectedFilings: number;
}

@Entity({ name: 'sec_daily_index_runs' })
export class SecDailyIndexRun {
  @PrimaryColumn({ type: 'uuid' })
  id!: string;

  @Column({ name: 'index_date', type: 'date' })
  indexDate!: string;

  @Column({ type: 'text' })
  status!: SecDailyIndexStatus;

  @Column({ name: 'started_at', type: 'timestamptz', default: () => 'now()' })
  startedAt!: Date;

  @Column({ name: 'finished_at', type: 'timestamptz', nullable: true })
  finishedAt!: Date | null;

  @Column({ type: 'jsonb', nullable: true })
  counts!: SecDailyIndexCounts | null;

  @Column({ type: 'text', nullable: true })
  error!: string | null;
}
