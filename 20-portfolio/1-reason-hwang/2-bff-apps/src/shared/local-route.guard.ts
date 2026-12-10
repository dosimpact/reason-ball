import { CanActivate, Injectable, NotFoundException } from '@nestjs/common';
import { appConfig } from './config.service';

@Injectable()
export class LocalRouteGuard implements CanActivate {
  canActivate(): boolean {
    if (!appConfig.localDevToolsEnabled) throw new NotFoundException();
    return true;
  }
}
