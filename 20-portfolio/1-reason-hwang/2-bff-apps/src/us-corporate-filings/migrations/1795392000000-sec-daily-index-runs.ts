import { MigrationInterface, QueryRunner } from 'typeorm';

export class SecDailyIndexRuns1795392000000 implements MigrationInterface {
  name = 'SecDailyIndexRuns1795392000000';

  async up(queryRunner: QueryRunner): Promise<void> {
    await queryRunner.query(`CREATE TABLE sec_daily_index_runs (
      id uuid PRIMARY KEY,
      index_date date NOT NULL,
      status text NOT NULL,
      started_at timestamptz NOT NULL DEFAULT now(),
      finished_at timestamptz,
      counts jsonb,
      error text,
      CONSTRAINT sec_daily_index_runs_state CHECK (
        (status = 'RUNNING' AND finished_at IS NULL AND counts IS NULL AND error IS NULL)
        OR (status = 'SUCCEEDED' AND finished_at IS NOT NULL AND counts IS NOT NULL AND error IS NULL)
        OR (status = 'FAILED' AND finished_at IS NOT NULL AND counts IS NULL AND error IS NOT NULL)
      )
    )`);
    await queryRunner.query(`CREATE UNIQUE INDEX sec_daily_index_one_success_per_date
      ON sec_daily_index_runs (index_date) WHERE status = 'SUCCEEDED'`);
    await queryRunner.query(`CREATE UNIQUE INDEX sec_daily_index_one_running_attempt
      ON sec_daily_index_runs (status) WHERE status = 'RUNNING'`);
    await queryRunner.query(`CREATE INDEX sec_daily_index_recent_attempts
      ON sec_daily_index_runs (started_at DESC, id DESC)`);
  }

  async down(queryRunner: QueryRunner): Promise<void> {
    await queryRunner.query('DROP TABLE sec_daily_index_runs');
  }
}
