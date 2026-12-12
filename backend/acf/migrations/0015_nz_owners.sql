-- additive: true
-- Owner request 2026-12-12: number of NZ owners when the listing states it (MotorCentral "NZ Owners"), else NULL.
ALTER TABLE vehicle_listings ADD COLUMN nz_owners INTEGER;
