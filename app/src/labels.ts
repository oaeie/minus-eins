import type { Action, DisposalRoute } from './api/types'

// German display names for the fixed values from the backend.

export const ACTION: Record<Action, string> = {
  sell: 'Verkaufen',
  donate: 'Spenden',
  dispose: 'Entsorgen',
}

export const ROUTE: Record<DisposalRoute, string> = {
  residual_waste_bin: 'Restmülltonne',
  organic_bin: 'Biotonne',
  paper_bin: 'Altpapiertonne',
  yellow_bag: 'Gelber Sack',
  recycling_center: 'Wertstoffhof',
  hazardous_waste_collection: 'Schadstoffsammlung',
  scrap_metal_collection: 'Metallabfuhr',
  landfill_brandholz: 'Deponie Brandholz',
  bulky_waste_collection: 'Sperrmüllabholung',
  green_waste_collection: 'Grünabfuhr',
  used_clothing_collection: 'Altkleidersammlung',
  retailer: 'Fachhandel',
  private_disposal_company: 'Privater Entsorger',
}
