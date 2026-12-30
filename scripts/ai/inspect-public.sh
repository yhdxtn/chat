#!/bin/sh
set -eu
docker inspect moect-ai-mysql --format '{{json .Config.Cmd}}'
docker inspect moect-ai-mysql --format '{{json .HostConfig.RestartPolicy}}'
docker exec moect-ai-mysql id mysql
find /etc/letsencrypt/live -mindepth 1 -maxdepth 1 -type d -printf '%f\n'
docker exec moect-ai-mysql sh -c 'MYSQL_PWD="$(cat /run/secrets/mysql-root)" exec mysql -u root -N -B -e "SELECT user,host,account_locked,ssl_type FROM mysql.user WHERE user IN (0x726f6f74,0x6d6f6563745f61695f726561646572,0x6d6f6563745f61695f777269746572); SELECT @@require_secure_transport,@@ssl_cert,@@ssl_key;"'
