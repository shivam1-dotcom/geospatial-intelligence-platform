-- Run once, as a DBA in the intended database, after applying 003_analytics.
-- Run inside a transaction. A name collision is an error, not an invitation to reuse a role.
CREATE ROLE geomind_reader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOINHERIT NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 8;
ALTER ROLE geomind_reader SET default_transaction_read_only = on;
ALTER ROLE geomind_reader SET statement_timeout = '2500ms';
ALTER ROLE geomind_reader SET lock_timeout = '500ms';
ALTER ROLE geomind_reader SET idle_in_transaction_session_timeout = '5s';
ALTER ROLE geomind_reader SET search_path = pg_catalog,pg_temp;
GRANT USAGE ON SCHEMA geo,public TO geomind_reader;
GRANT SELECT ON geo.analytics_days,geo.analytics_zones TO geomind_reader;
