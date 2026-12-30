#!/bin/sh
set -eu
umask 077
test ! -e /root/moect-ai/reader-password
result=$(docker exec -i moect-ai-mysql sh -c 'MYSQL_PWD="$(cat /run/secrets/mysql-root)" exec mysql -u root --default-character-set=utf8mb4 -N -B' < /root/moect-ai/schema-reader.sql)
password=$(printf '%s\n' "$result" | awk -F '\t' '$1 == "moect_ai_reader" {print $3}')
test -n "$password"
printf '%s' "$password" > /root/moect-ai/reader-password
chmod 600 /root/moect-ai/reader-password
