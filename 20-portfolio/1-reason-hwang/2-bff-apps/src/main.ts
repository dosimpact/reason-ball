import 'reflect-metadata';
import { NestFactory } from '@nestjs/core';

import { AppModule } from './app.module';
import { configureAppHttp } from './app-http';
import { AppConfigService } from './shared/config.service';
import { createAppLogger } from './shared/logger';

async function bootstrap() {
  const app = await NestFactory.create(AppModule, { logger: createAppLogger() });
  configureAppHttp(app);

  const settings = app.get(AppConfigService);
  await app.listen(settings.appPort, settings.appHost);
}

void bootstrap();
