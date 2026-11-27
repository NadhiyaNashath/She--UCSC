// The base map provider is a setting, so it can change without touching feature code. Tile requests go to the
// provider and reveal which map area is being viewed; no case or report data is sent.
export const baseMap = {
  tileUrl: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  maxZoom: 18,
  // Cells are about 1 km wide, so zooming further would suggest more precision than the data has.
  cellFocusZoom: 14,
  districtZoom: 12,
}
