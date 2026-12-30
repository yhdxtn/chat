-- 目标数据库：moect_ai（专用微信归档库，不使用数梦业务库）
-- 用途：保存用户在 Moect 中明确勾选的会话文本，供本机 AI 检索桥接查询。
-- 可重复执行：是；先建库，后建表。不会删除或覆盖现有数据。
-- 目标表：moect_ai.moect_ai_message；影响范围仅为本专用库。
CREATE DATABASE IF NOT EXISTS `moect_ai`
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE `moect_ai`;

CREATE TABLE IF NOT EXISTS `moect_ai_message` (
  `source_key` CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `account_key` CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `session_id` VARCHAR(255) NOT NULL,
  `sender` VARCHAR(255) NOT NULL,
  `kind` VARCHAR(80) NOT NULL,
  `sent_at` BIGINT UNSIGNED NOT NULL,
  `body` MEDIUMTEXT NOT NULL,
  `updated_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`source_key`),
  KEY `idx_account_session_time` (`account_key`, `session_id`, `sent_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
