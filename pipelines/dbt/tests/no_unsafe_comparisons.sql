select w.dataset_id,w.zone_id,w.local_day
from {{ ref('weekly_change') }} as w
join {{ ref('zone_days') }} as d using (dataset_id,zone_id,local_day)
left join {{ ref('zone_days') }} as p
    on d.dataset_id = p.dataset_id and d.zone_id = p.zone_id and p.local_day = d.local_day-7
where (w.change is not null) is distinct from coalesce(p.complete and d.complete and p.expected_bins=d.expected_bins,false)
   or (w.change_fraction is not null and (w.change is null or coalesce(w.prior_week_pickups,0)=0))
   or (w.change is not null and w.change <> w.complete_pickups-w.prior_week_pickups)
