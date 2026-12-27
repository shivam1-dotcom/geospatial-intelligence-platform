-- Comparable civil dates only. Tests exclude unequal support such as a daylight-saving shift.
select
    t.dataset_id, t.zone_id, t.local_day, z.zone_name, z.borough,
    t.complete_pickups,
    p.complete_pickups as prior_week_pickups,
    case when p.expected_bins = t.expected_bins
         then t.complete_pickups - p.complete_pickups end as change,
    case when p.expected_bins = t.expected_bins
         then (t.complete_pickups - p.complete_pickups)::numeric
              / nullif(p.complete_pickups, 0) end as change_fraction
from {{ ref('zone_days') }} as t
join {{ ref('zone_dimensions') }} as z using (zone_id)
left join {{ ref('zone_days') }} as p
    on t.dataset_id = p.dataset_id and t.zone_id = p.zone_id
   and t.local_day - 7 = p.local_day
