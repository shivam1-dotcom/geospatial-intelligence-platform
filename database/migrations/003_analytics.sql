-- Expose only aggregate measures, public zone geography and calendar categories.
-- The login and grants are provisioned separately by an administrator.
CREATE VIEW geo.analytics_days AS
 SELECT d.dataset_id,d.zone_id,d.local_day,c.is_weekend,d.recorded,d.covered_bins,d.expected_bins
 FROM geo.daily_zone AS d
 JOIN geo.dim_date AS c ON d.local_day=c.day;

CREATE VIEW geo.analytics_zones AS
 SELECT zone_id,name,borough,anchor,shape
 FROM geo.dim_zone WHERE city_id='nyc';

REVOKE ALL ON geo.analytics_days,geo.analytics_zones FROM PUBLIC;
