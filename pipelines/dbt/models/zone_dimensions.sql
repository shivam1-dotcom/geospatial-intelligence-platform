-- The geometry stays in the source. Publish typed descriptive attributes and geodesic area.
select
    zone_id,
    name as zone_name,
    borough,
    st_area(shape::geography) / 1000000.0 as area_km2,
    st_x(anchor) as longitude,
    st_y(anchor) as latitude
from {{ source('geo', 'analytics_zones') }}
