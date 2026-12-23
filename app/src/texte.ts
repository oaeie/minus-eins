import type { Aktion, Entsorgungsweg } from './api/typen'

// Anzeigenamen für die festen Werte aus dem Backend.

export const AKTION: Record<Aktion, string> = {
  verkaufen: 'Verkaufen',
  spenden: 'Spenden',
  entsorgen: 'Entsorgen',
}

export const WEG: Record<Entsorgungsweg, string> = {
  restmuelltonne: 'Restmülltonne',
  biotonne: 'Biotonne',
  altpapiertonne: 'Altpapiertonne',
  gelber_sack: 'Gelber Sack',
  wertstoffhof: 'Wertstoffhof',
  schadstoffsammlung: 'Schadstoffsammlung',
  metallabfuhr: 'Metallabfuhr',
  deponie_brandholz: 'Deponie Brandholz',
  sperrmuellabholung: 'Sperrmüllabholung',
  gruenabfuhr: 'Grünabfuhr',
  altkleidersammlung: 'Altkleidersammlung',
  fachhandel: 'Fachhandel',
  privater_entsorger: 'Privater Entsorger',
}
