// Runtime configuration (overwritten by the container entrypoint from environment variables).
window.__env = {
  apiBaseUrl: "",
  keycloakUrl: "http://localhost:8180",
  keycloakRealm: "bank",
  keycloakClientId: "bank-web",
};
