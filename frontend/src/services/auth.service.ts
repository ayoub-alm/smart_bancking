import { Injectable, computed, inject } from '@angular/core';
import Keycloak from 'keycloak-js';
import { KEYCLOAK_EVENT_SIGNAL, KeycloakEventType } from 'keycloak-angular';
import { AppRole } from '../enums/request-status.enum';

/**
 * Thin facade over the keycloak-js instance provided by keycloak-angular.
 * Roles shown here only drive the UI: every permission is re-checked by the API.
 */
@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly keycloak = inject(Keycloak);
  private readonly events = inject(KEYCLOAK_EVENT_SIGNAL);

  /** Re-evaluated when Keycloak emits Ready / AuthRefreshSuccess / AuthLogout. */
  private readonly authenticated = computed(() => {
    const type = this.events().type;
    return type !== KeycloakEventType.AuthLogout && !!this.keycloak.authenticated;
  });

  readonly roles = computed<AppRole[]>(() => {
    if (!this.authenticated()) return [];
    const roles = this.keycloak.realmAccess?.roles ?? [];
    return Object.values(AppRole).filter((r) => roles.includes(r));
  });

  readonly username = computed(() => (this.authenticated() ? ((this.keycloak.tokenParsed?.['preferred_username'] as string) ?? '') : ''));

  readonly fullName = computed(() => {
    const t = this.authenticated() ? this.keycloak.tokenParsed : undefined;
    return t ? `${t['given_name'] ?? ''} ${t['family_name'] ?? ''}`.trim() || this.username() : '';
  });

  hasRole(role: AppRole | string): boolean {
    return this.roles().includes(role as AppRole);
  }

  login(): Promise<void> {
    return this.keycloak.login();
  }

  logout(): Promise<void> {
    return this.keycloak.logout({ redirectUri: window.location.origin });
  }
}
