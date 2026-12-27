select dataset_id, zone_id, local_day
from {{ ref('zone_days') }} as d
full join {{ source('geo', 'analytics_days') }} as s using (dataset_id, zone_id, local_day)
where d.dataset_id is null or s.dataset_id is null
   or (d.recorded, d.covered_bins, d.expected_bins, d.is_weekend) is distinct from
      (s.recorded, s.covered_bins, s.expected_bins, s.is_weekend)
