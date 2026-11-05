interface RuntimeEnv {
  apiBaseUrl: string;
  keycloakUrl: string;
  keycloakRealm: string;
  keycloakClientId: string;
}

const runtime: Partial<RuntimeEnv> = (window as unknown as { __env?: RuntimeEnv }).__env ?? {};

export const environment = {
  production: false,
  baseUrl: runtime.apiBaseUrl ?? '',
  keycloak: {
    url: runtime.keycloakUrl ?? 'http://localhost:8180',
    realm: runtime.keycloakRealm ?? 'bank',
    clientId: runtime.keycloakClientId ?? 'bank-web',
  },
};
