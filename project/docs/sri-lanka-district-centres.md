# Sri Lankan district reference points

Build Step 4 public configuration provenance; checked 2026-11-25.

All 25 coordinates below come from the named **GeoNames second-order administrative division (ADM2)** records in the [GeoNames Sri Lanka listing](https://www.geonames.org/advanced-search.html?country=LK&featureClass=A&q=&startRow=0). They are public WGS84 administrative reference points, rounded to four decimal places. The frontend list supplied stable IDs and ordering only, not these coordinate values. Existing frontend en/si/ta labels supply names; every configured names_need_native_review flag is true. Monaragala is the frontend spelling; the source record is labelled Moneragala District.

**Verification status for every row:** matched to the published GeoNames ADM2 value and checked against the configured Sri Lanka bounding box. **Unverified for every row:** official Survey Department approval, geometric centroid status, individual district-polygon containment and suitability as a town/office location. No surveyed/map inspection is claimed. A bounding-box test is not a district-boundary test. Do not substitute the capital-town coordinates from the frontend or describe these as exact centroids. No value was invented or interpolated; the only numeric transformation is rounding.

**Map review gate:** Colombo's configured reference point lies well east of Colombo city; Jaffna's reference point may lie near water. Neither point, nor any of the other 23, was checked against district polygons. Someone must spot-check the references and intended district display on a map before the app shows **any district** on a map, record the reviewer/source/outcome, and resolve unsuitable points or choose a reviewed district representation. These observations are review warnings, not a claim that a map/polygon review has been completed. Do not silently replace the values or treat being inside the country bounding box as district containment.

These are **administrative reference points, not report/incident locations**. Four-decimal formatting does not imply positional accuracy. District-only reports must never be plotted at these points, used for hotspot clustering or route exposure, or added to a spatial hotspot's minimum-report count. They contribute only to district-level totals. Passing the manual map review does not lift that prohibition: district reports remain non-point reports even if the app later shows a reviewed district boundary/label.

GeoNames attributes its data under [Creative Commons Attribution 4.0](https://www.geonames.org/about.html). Attribution: GeoNames; adapted here by rounding and mapping identifiers, checked on the date above. Preserve attribution if this dataset is redistributed. These public reference points are separate from private report/GPS data; district reports still store district IDs, not these administrative reference points.

| Stable ID | English name | Reference latitude | Reference longitude | Source record | Verification |
| --- | --- | --- | --- | --- | --- |
| colombo | Colombo | 6.8664 | 80.0166 | GeoNames ADM2: Colombo District | Source/bounds checked; official centroid unverified |
| gampaha | Gampaha | 7.1333 | 80.0000 | GeoNames ADM2: Gampaha District | Source/bounds checked; official centroid unverified |
| kalutara | Kalutara | 6.6031 | 80.1026 | GeoNames ADM2: Kalutara District | Source/bounds checked; official centroid unverified |
| kandy | Kandy | 7.3044 | 80.7073 | GeoNames ADM2: Kandy District | Source/bounds checked; official centroid unverified |
| matale | Matale | 7.6598 | 80.7073 | GeoNames ADM2: Matale District | Source/bounds checked; official centroid unverified |
| nuwara_eliya | Nuwara Eliya | 6.9785 | 80.7133 | GeoNames ADM2: Nuwara Eliya District | Source/bounds checked; official centroid unverified |
| galle | Galle | 6.2500 | 80.2500 | GeoNames ADM2: Galle District | Source/bounds checked; official centroid unverified |
| matara | Matara | 6.1329 | 80.5280 | GeoNames ADM2: Matara District | Source/bounds checked; official centroid unverified |
| hambantota | Hambantota | 6.2544 | 81.1111 | GeoNames ADM2: Hambantota District | Source/bounds checked; official centroid unverified |
| jaffna | Jaffna | 9.7500 | 80.0833 | GeoNames ADM2: Jaffna District | Source/bounds checked; official centroid unverified |
| kilinochchi | Kilinochchi | 9.3949 | 80.4089 | GeoNames ADM2: Kilinochchi District | Source/bounds checked; official centroid unverified |
| mannar | Mannar | 8.8667 | 80.0833 | GeoNames ADM2: Mannar District | Source/bounds checked; official centroid unverified |
| vavuniya | Vavuniya | 8.8613 | 80.4758 | GeoNames ADM2: Vavuniya District | Source/bounds checked; official centroid unverified |
| mullaitivu | Mullaitivu | 9.2500 | 80.5499 | GeoNames ADM2: Mullaitivu District | Source/bounds checked; official centroid unverified |
| batticaloa | Batticaloa | 7.7500 | 81.4997 | GeoNames ADM2: Batticaloa District | Source/bounds checked; official centroid unverified |
| ampara | Ampara | 7.0833 | 81.7500 | GeoNames ADM2: Ampara District | Source/bounds checked; official centroid unverified |
| trincomalee | Trincomalee | 8.5833 | 81.0833 | GeoNames ADM2: Trincomalee District | Source/bounds checked; official centroid unverified |
| kurunegala | Kurunegala | 7.7500 | 80.2500 | GeoNames ADM2: Kurunegala District | Source/bounds checked; official centroid unverified |
| puttalam | Puttalam | 8.0454 | 79.9319 | GeoNames ADM2: Puttalam District | Source/bounds checked; official centroid unverified |
| anuradhapura | Anuradhapura | 8.3333 | 80.5000 | GeoNames ADM2: Anuradhapura District | Source/bounds checked; official centroid unverified |
| polonnaruwa | Polonnaruwa | 8.0000 | 81.0000 | GeoNames ADM2: Polonnaruwa District | Source/bounds checked; official centroid unverified |
| badulla | Badulla | 6.9847 | 81.0564 | GeoNames ADM2: Badulla District | Source/bounds checked; official centroid unverified |
| monaragala | Monaragala | 6.6667 | 81.3333 | GeoNames ADM2: Moneragala District | Source/bounds checked; official centroid unverified |
| ratnapura | Ratnapura | 6.5831 | 80.5833 | GeoNames ADM2: Ratnapura District | Source/bounds checked; official centroid unverified |
| kegalle | Kegalle | 7.1167 | 80.3333 | GeoNames ADM2: Kegalle District | Source/bounds checked; official centroid unverified |

The Sinhala and Tamil labels were copied unchanged from frontend/src/i18n/locales/{si,ta}/reporting.json. They are existing app labels, not newly verified translations; native speakers must review them. No frontend files were changed. Tests read the checked-in frontend IDs/labels without contacting a provider. Historical community coordinate datasets and GeoNames town records were considered but not used; the final selection consistently uses ADM2 records.
