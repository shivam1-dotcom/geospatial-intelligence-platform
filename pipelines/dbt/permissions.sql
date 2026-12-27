-- Run as the warehouse owner once for an existing isolated login named geomind_transform.
-- Provision its password separately through the deployment secret manager.
BEGIN;
CREATE SCHEMA IF NOT EXISTS geomind_mart AUTHORIZATION geomind_transform;
REVOKE ALL ON SCHEMA geomind_mart FROM PUBLIC;
GRANT USAGE ON SCHEMA geo TO geomind_transform;
GRANT SELECT ON geo.analytics_days, geo.analytics_zones TO geomind_transform;
COMMIT;
