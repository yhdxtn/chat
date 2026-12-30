#!/bin/sh
set -eu
docker exec moect-ai-mysql sh -c 'MYSQL_PWD="$(cat /run/secrets/mysql-app)" exec mysql -u moect_ai_writer --default-character-set=utf8mb4 -D moect_ai -N -e "SELECT VERSION(); SHOW TABLES; SELECT COUNT(*) FROM moect_ai_message;"'
