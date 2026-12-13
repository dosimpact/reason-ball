import type { INestApplication } from '@nestjs/common';
import { DocumentBuilder, SwaggerModule } from '@nestjs/swagger';
import type { Express } from 'express';

import { createRemotesMiddleware } from './remote-delivery/remotes.middleware';
import { AppConfigService } from './shared/config.service';

const SWAGGER_UI_PATH = 'docs/sec';
const SWAGGER_JSON_PATH = 'docs/sec/openapi.json';
const SWAGGER_YAML_PATH = 'docs/sec/openapi.yaml';

export function configureAppHttp(app: INestApplication): void {
  const settings = app.get(AppConfigService);
  if (settings.corsAllowedOrigins.length > 0) {
    app.enableCors({ origin: settings.corsAllowedOrigins });
  }
  if (!settings.localDevToolsEnabled) return;

  const expressApp = app.getHttpAdapter().getInstance() as Express;
  const serveRemotes = createRemotesMiddleware();
  expressApp.use('/remotes/:name', (request, response, next) => {
    void serveRemotes(request, response, next).catch(next);
  });
  if (settings.swaggerEnabled) {
    configureSwagger(app);
  }
}

function configureSwagger(app: INestApplication): void {
  const config = new DocumentBuilder()
    .setTitle('Reason Hwang SEC API')
    .setDescription('SEC EDGAR company and filing collection endpoints exposed through the BFF.')
    .setVersion('0.1.0')
    .addTag('SEC Collector')
    .build();

  const documentFactory = () =>
    SwaggerModule.createDocument(app, config, {
      operationIdFactory: (_controllerKey, methodKey) => methodKey,
    });

  SwaggerModule.setup(SWAGGER_UI_PATH, app, documentFactory, {
    customSiteTitle: 'Reason Hwang SEC API Docs',
    jsonDocumentUrl: SWAGGER_JSON_PATH,
    yamlDocumentUrl: SWAGGER_YAML_PATH,
    swaggerOptions: {
      persistAuthorization: true,
    },
  });
}
