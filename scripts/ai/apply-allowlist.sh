#!/bin/sh
set -eu
docker exec -i moect-ai-mysql sh -c 'MYSQL_PWD="$(cat /run/secrets/mysql-app)" exec mysql -u moect_ai_writer --default-character-set=utf8mb4' < /root/moect-ai/schema-allowlist.sql
