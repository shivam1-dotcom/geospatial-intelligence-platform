SET search_path=geo,public;
SET TIME ZONE 'UTC';

-- Nearest representative points measured in metres.
SELECT name, ST_Distance(anchor::geography,p::geography) AS metres
FROM dim_zone CROSS JOIN (SELECT ST_SetSRID(ST_Point(-73.985,40.758),4326) p) x
ORDER BY anchor::geography <-> p::geography LIMIT 5;

-- Bounding box, exact point coverage and projected area.
SELECT zone_id, name, ST_Area(ST_Transform(shape,32618))/1e6 AS km2
FROM dim_zone
WHERE shape && ST_MakeEnvelope(-74,40.7,-73.95,40.8,4326)
AND ST_Covers(shape,ST_SetSRID(ST_Point(-73.985,40.758),4326));

-- Population attribution is area-weighted with a uniform within-tract assumption.
SELECT z.zone_id,t.vintage,sum(p.population * ST_Area(ST_Transform(ST_Intersection(z.shape,t.shape),32618))
    / nullif(ST_Area(ST_Transform(t.shape,32618)),0)) AS allocated_population
FROM dim_zone z JOIN census_tracts t ON ST_Intersects(t.shape,z.shape)
JOIN fact_population p USING(geoid,vintage) GROUP BY 1,2;

-- Index and partition-pruning inspection for one hour in a selected zone.
EXPLAIN (ANALYZE, BUFFERS) SELECT dataset_id, sum(pickups)
  FROM fact_zone_demand WHERE zone_id=161 AND ts>='2024-01-18 12:00+00'
  AND ts<'2024-01-18 13:00+00' GROUP BY 1;

SELECT dataset_id,borough,local_day,sum(recorded) AS pickups
FROM daily_zone JOIN dim_zone USING(zone_id)
WHERE covered_bins=expected_bins GROUP BY 1,2,3 ORDER BY 4 DESC LIMIT 10;
