-- migrate:up
-- What kind of place each location is, and where its coordinates come from, so the map and
-- the value page can say both. The table has no rows yet, so location_type can be required.
-- Dashboard types: RE residential, NR non-residential, SC school, HY hydrant.
ALTER TABLE locations
    ADD COLUMN location_type text NOT NULL CHECK (location_type IN (
        'residential', 'non_residential', 'school', 'hydrant', 'street_intersection')),
    -- safe_waters_dashboard: the Safe Waters JBPHH Drinking Water Monitoring Dashboard's
    -- coordinate, which the dashboard marks as estimated. manual_marker: placed by hand,
    -- as for the three DOH street intersections.
    ADD COLUMN coordinate_source text CHECK (coordinate_source IN ('safe_waters_dashboard', 'manual_marker')),
    ADD CONSTRAINT locations_coordinates_have_source_check
        CHECK ((coordinate_source IS NULL) = (latitude IS NULL));

-- migrate:down
