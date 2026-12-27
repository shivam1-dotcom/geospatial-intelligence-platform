-- Daily pickup totals by borough and for the entire installed study area.
select
    d.dataset_id, d.local_day,
    case when grouping(z.borough) = 1 then 'study' else 'borough' end as level_name,
    case when grouping(z.borough) = 1 then 'All zones' else z.borough end as area_name,
    count(*) as zones,
    sum(d.recorded) as recorded,
    sum(d.covered_bins) as covered_bins,
    sum(d.expected_bins) as expected_bins,
    sum(d.covered_bins)::numeric / nullif(sum(d.expected_bins), 0) as completeness,
    case when bool_and(d.complete) then sum(d.recorded) end as complete_pickups
from {{ ref('zone_days') }} as d
join {{ ref('zone_dimensions') }} as z using (zone_id)
group by d.dataset_id, d.local_day, grouping sets ((z.borough), ())
