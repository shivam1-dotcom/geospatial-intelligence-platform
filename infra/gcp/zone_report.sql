-- GoogleSQL. Set the default dataset to the deployment's NYC dataset.
-- Bind @release (STRING), @first (DATE) and @end_exclusive (DATE).
-- Report exposure and partial coverage instead of treating missing counts as zero.
WITH totals AS (
  SELECT dataset_id, zone_id, COUNT(*) AS local_days,
         SUM(recorded) AS recorded_pickups,
         SUM(covered_bins) AS observed, SUM(expected_bins) AS expected
    FROM zone_days
   WHERE local_day >= @first AND local_day < @end_exclusive
     AND dataset_id = @release
   GROUP BY dataset_id, zone_id
)
SELECT zone_id, zone_name, borough, local_days, recorded_pickups,
       SAFE_DIVIDE(observed, expected) AS coverage,
       SAFE_DIVIDE(recorded_pickups, observed) AS pickups_per_covered_quarter,
       ST_COVERS(boundary, anchor) AS anchor_inside,
       ST_AREA(boundary) / 1000000 AS square_km
  FROM totals JOIN zone_geography USING (dataset_id, zone_id)
 ORDER BY recorded_pickups DESC, zone_id;
