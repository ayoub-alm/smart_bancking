#!/bin/sh
# Writes runtime configuration so one image works in every environment (no rebuild per URL).
set -e
cat > /usr/share/nginx/html/env.js <<EOF
window.__env = {
  apiBaseUrl: "${API_BASE_URL:-}",
  keycloakUrl: "${KEYCLOAK_URL:-http://localhost:8080}",
  keycloakRealm: "${KEYCLOAK_REALM:-bank}",
  keycloakClientId: "${KEYCLOAK_CLIENT_ID:-bank-web}",
};
EOF
