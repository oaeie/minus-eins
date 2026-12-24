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
  glass_container: 'Glascontainer (Wertstoffstation)',
  hazardous_waste_collection: 'Schadstoffsammlung',
  scrap_metal_collection: 'Metallabfuhr',
  landfill_brandholz: 'Deponie Brandholz',
  bulky_waste_collection: 'Sperrmüllabholung',
  green_waste_collection: 'Grünabfuhr',
  used_clothing_collection: 'Altkleidersammlung',
  retailer: 'Fachhandel',
  private_disposal_company: 'Privater Entsorger',
}

// The city's waste guide, for users who want to check a rule themselves.
export const WASTE_GUIDE_URL =
  'https://www.bad-homburg.de/de/stadt/betriebshof/abfallmanagement/abfall-abc'

// The city's waste advice service: where every referral sends the user.
export const WASTE_ADVICE_URL =
  'https://www.bad-homburg.de/de/stadt/betriebshof/abfallmanagement/abfallberatung'

// The longest description the backend accepts (api.py, Description).
export const DESCRIPTION_MAX = 200

// German plural for the counter and its announcement.
export const itemsGone = (count: number) =>
  `${count} ${count === 1 ? 'Gegenstand' : 'Gegenstände'} weg`
