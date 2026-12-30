-- 目标数据库：moect_ai（专用微信归档库）
-- 用途：记录用户在 Moect 中启用的 AI 会话白名单，供公网只读接口校验。
-- 可重复执行：是；必须先执行“微信AI检索专用库与消息表-20261207.sql”。
-- 目标表：moect_ai.moect_ai_session；仅新增独立表，不修改历史消息。
USE `moect_ai`;

CREATE TABLE IF NOT EXISTS `moect_ai_session` (
  `account_key` CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `session_id` VARCHAR(255) NOT NULL,
  `display_name` VARCHAR(255) NOT NULL,
  `enabled` TINYINT(1) NOT NULL DEFAULT 0,
  `updated_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`account_key`, `session_id`),
  KEY `idx_enabled` (`enabled`, `account_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
