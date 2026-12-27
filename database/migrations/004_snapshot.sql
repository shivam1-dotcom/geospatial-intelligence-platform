-- Small offline releases have no row-level trips or zone-quarter fact load.
-- Keep them separate so a later full load can use the same version identifier.
CREATE TABLE geo.snapshot (
  dataset_id text PRIMARY KEY,
  digest text NOT NULL CHECK (digest ~ '^[a-f0-9]{64}$'),
  loaded_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE geo.snapshot_days (
  dataset_id text REFERENCES geo.snapshot, zone_id smallint REFERENCES geo.dim_zone,
  local_day date REFERENCES geo.dim_date, recorded bigint CHECK (recorded>=0),
  covered_bins bigint NOT NULL, expected_bins bigint NOT NULL,
  PRIMARY KEY(dataset_id,zone_id,local_day),
  CHECK (expected_bins IN (92,96,100)),
  CHECK (covered_bins BETWEEN 0 AND expected_bins),
  CHECK ((covered_bins=0)=(recorded IS NULL))
);

CREATE OR REPLACE VIEW geo.analytics_days AS
 SELECT d.dataset_id,d.zone_id,d.local_day,c.is_weekend,d.recorded,d.covered_bins,d.expected_bins
 FROM geo.daily_zone AS d JOIN geo.dim_date AS c ON d.local_day=c.day
 UNION ALL
 SELECT s.dataset_id,s.zone_id,s.local_day,c.is_weekend,s.recorded,s.covered_bins,s.expected_bins
 FROM geo.snapshot_days AS s JOIN geo.dim_date AS c ON s.local_day=c.day
 WHERE NOT EXISTS (SELECT 1 FROM geo.dataset AS f WHERE f.dataset_id=s.dataset_id);

REVOKE ALL ON geo.snapshot,geo.snapshot_days FROM PUBLIC;
