select dataset_id, zone_id, local_day from {{ ref('zone_days') }}
where expected_bins <> extract(epoch from (
    ((local_day + 1)::timestamp at time zone 'America/New_York')
    - (local_day::timestamp at time zone 'America/New_York')
)) / 900
or covered_bins not between 0 and expected_bins
or (recorded is null) <> (covered_bins = 0)
or (complete_pickups is null) = complete
or recorded < 0
or is_weekend <> (extract(isodow from local_day) >= 6)
