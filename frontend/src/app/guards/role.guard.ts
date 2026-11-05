import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from '../../services/auth.service';
import { AppRole } from '../../enums/request-status.enum';

/** UI guard only (UX): the API enforces the real authorization on every call. */
export const roleGuard =
  (...roles: AppRole[]): CanActivateFn =>
  () => {
    const auth = inject(AuthService);
    return roles.some((r) => auth.hasRole(r)) ? true : inject(Router).parseUrl('/forbidden');
  };
