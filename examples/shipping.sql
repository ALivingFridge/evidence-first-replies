SELECT p.parcel, p.units
FROM parcels AS p
WHERE p.ordered_on BETWEEN '2025-02-01' AND '2025-02-28'
  AND LOWER(p.bin) GLOB 'cold-*'
ORDER BY p.parcel;
