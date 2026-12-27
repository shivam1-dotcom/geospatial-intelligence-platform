{{
    config(
        materialized='incremental',
        incremental_strategy='delete+insert',
        unique_key=['dataset_id','zone_id','local_day'],
        on_schema_change='fail',
        indexes=[{'columns':['dataset_id','zone_id','local_day'], 'unique':true}]
    )
}}

with incoming as (
    select
        dataset_id, zone_id, local_day, is_weekend, recorded, covered_bins, expected_bins,
        covered_bins = expected_bins as complete,
        case when covered_bins = expected_bins then recorded end as complete_pickups,
        recorded::numeric / nullif(covered_bins, 0) as mean_per_observed_quarter
    from {{ source('geo', 'analytics_days') }}
)
select i.* from incoming as i
{% if is_incremental() %}
-- Catch older corrections as well as new releases. Deletions fail the parity check.
left join {{ this }} as prior using (dataset_id, zone_id, local_day)
where prior.zone_id is null
   or (i.is_weekend, i.recorded, i.covered_bins, i.expected_bins)
      is distinct from
      (prior.is_weekend, prior.recorded, prior.covered_bins, prior.expected_bins)
{% endif %}
