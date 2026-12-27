select zone_id from {{ source('geo', 'analytics_zones') }}
where not st_isvalid(shape) or not st_covers(shape, anchor) or st_srid(shape) <> 4326
   or st_isempty(shape) or st_area(shape::geography) <= 0
