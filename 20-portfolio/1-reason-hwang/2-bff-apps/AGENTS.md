# BFF package guidance

Read the workspace [document map](../docs/INDEX.md) and [directory policy](../docs/stock/INDEX.md#bff-routes-001).

- `AppModule` installs `UsCorporateFilingsModule` in all profiles and `OpenDartModule` for local development. Each feature declares its own route prefix. See [BFF route policy](../docs/stock/INDEX.md#bff-routes-001).
- Shared configuration: `src/shared/config.service.ts`. External SEC client, external types and specification: `src/lib/sec/`.
- Domain `entity/` holds TypeORM entities and DTOs; `service/` holds company, filing query and backfill services.
- Backfill POST endpoints stream SSE; persist filing state, not execution jobs. Preserve historical migrations and existing content.
- Follow the workspace [API and browser validation rules](../docs/stock/INDEX.md#validation) and record reproducible evidence in the integrated design.
