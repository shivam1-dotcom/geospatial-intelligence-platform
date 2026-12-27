with b as (
    select dataset_id, local_day, sum(zones) as zones, sum(recorded) as recorded,
        sum(covered_bins) as covered, sum(expected_bins) as expected
    from {{ ref('area_days') }} where level_name = 'borough' group by 1, 2
), a as (
    select * from {{ ref('area_days') }} where level_name = 'study'
)
select dataset_id, local_day
from a full join b using (dataset_id, local_day)
where a.dataset_id is null or b.dataset_id is null
   or (a.zones, a.recorded, a.covered_bins, a.expected_bins) is distinct from
      (b.zones, b.recorded, b.covered, b.expected)
   or a.completeness not between 0 and 1
