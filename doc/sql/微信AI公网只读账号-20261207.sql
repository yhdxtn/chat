-- 目标数据库：moect_ai；目标账号：仅供本机公网 API 服务读取。
-- 用途：创建独立只读账号，不把密码写入 SQL；MySQL 生成随机密码并由执行脚本安全保存。
-- 可重复执行：账号与授权语句幂等；密码仅在首次创建时返回。
-- 前置脚本：微信AI检索专用库与消息表-20261207.sql、微信AI检索授权会话表-20261207.sql。
USE `moect_ai`;
CREATE USER IF NOT EXISTS 'moect_ai_reader'@'%' IDENTIFIED BY RANDOM PASSWORD;
GRANT SELECT ON `moect_ai`.* TO 'moect_ai_reader'@'%';
