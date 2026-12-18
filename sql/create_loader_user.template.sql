-- Creates the restricted MySQL user that the loaders connect as.
--
-- How to use:
--   1. Run sql/create_schema.sql first (this file needs the database to exist).
--   2. Copy this file to sql/create_loader_user.sql. That copy is git-ignored.
--   3. Replace CHANGE_ME_PASSWORD with a real password, and put the same
--      password in .env as MYSQL_PASSWORD (with MYSQL_USER=aqi_loader).
--   4. Run the copy as the MySQL root user. Never commit the copy.
--
-- aqi_loader can read, insert and update rows, but it cannot drop, alter or
-- delete anything. A bug in a loader, or a leaked .env, cannot destroy the data.

CREATE USER 'aqi_loader'@'localhost' IDENTIFIED BY 'CHANGE_ME_PASSWORD';
GRANT SELECT, INSERT, UPDATE ON india_air_quality.* TO 'aqi_loader'@'localhost';
