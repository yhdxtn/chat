-- 目标数据库：mysql 系统库（专用 MySQL 实例）。
-- 用途：建立可通过 TLS 管理多个业务库的独立账号；不包含密码、地址或真实连接串。
-- 可重复执行：是。已有账号不会重置密码。
-- 前置条件：服务器已启用 TLS；执行后须验证新账号连接，再锁定远程 root。
-- 影响范围：仅 mysql.user 和授权表；不修改业务数据。
USE mysql;
CREATE USER IF NOT EXISTS 'sql_admin'@'%' IDENTIFIED BY RANDOM PASSWORD REQUIRE SSL;
GRANT ALL PRIVILEGES ON *.* TO 'sql_admin'@'%' WITH GRANT OPTION;
