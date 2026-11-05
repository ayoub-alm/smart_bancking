import { TestBed } from '@angular/core/testing';
import { ActivatedRouteSnapshot, Router, RouterStateSnapshot, UrlTree, provideRouter } from '@angular/router';
import { AuthService } from '../../services/auth.service';
import { AppRole } from '../../enums/request-status.enum';
import { roleGuard } from './role.guard';

describe('roleGuard', () => {
  function run(userRoles: AppRole[], required: AppRole[]) {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), { provide: AuthService, useValue: { hasRole: (r: AppRole) => userRoles.includes(r) } }],
    });
    return TestBed.runInInjectionContext(() => roleGuard(...required)({} as ActivatedRouteSnapshot, {} as RouterStateSnapshot));
  }

  it('lets a user with the role through', () => {
    expect(run([AppRole.ADVISOR], [AppRole.ADVISOR])).toBe(true);
  });

  it('accepts any of several roles (multi-role users)', () => {
    expect(run([AppRole.SUPERVISOR], [AppRole.ADVISOR, AppRole.SUPERVISOR])).toBe(true);
  });

  it('redirects to /forbidden otherwise', () => {
    const result = run([AppRole.CLIENT], [AppRole.SUPERVISOR]);
    expect(result).toBeInstanceOf(UrlTree);
    expect(TestBed.inject(Router).serializeUrl(result as UrlTree)).toBe('/forbidden');
  });
});
