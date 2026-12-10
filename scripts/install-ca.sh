#!/usr/bin/env bash
# Установка корневого и промежуточного CA Минцифры РФ в системное хранилище Ubuntu.
# Запуск: sudo bash scripts/install-ca.sh
set -euo pipefail

DEST=/usr/local/share/ca-certificates
ROOT_URL=https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt
SUB_URL=https://gu-st.ru/content/lending/russian_trusted_sub_ca_pem.crt

install -d "$DEST"
curl -fsSL "$ROOT_URL" -o "$DEST/russian_trusted_root_ca.crt"
curl -fsSL "$SUB_URL" -o "$DEST/russian_trusted_sub_ca.crt"
chmod 644 "$DEST"/russian_trusted_*.crt

update-ca-certificates

echo "--- цепочка platform-api2.max.ru ---"
openssl s_client -connect platform-api2.max.ru:443 \
    -servername platform-api2.max.ru \
    -CAfile /etc/ssl/certs/ca-certificates.crt </dev/null 2>/dev/null \
    | grep -E "^(subject|issuer)=|Verify return code"

echo "--- curl (ожидается любой HTTP-код, кроме ошибки TLS) ---"
curl -sS -o /dev/null -w 'HTTP %{http_code}\n' https://platform-api2.max.ru/
