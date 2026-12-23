/* Erzeugt aus src/api/schema.json mit npm run typen. Nicht von Hand ändern. */

/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Aktion".
 */
export type Aktion = "verkaufen" | "spenden" | "entsorgen";
export type Id = string;
export type Gegenstand = string;
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Kategorie".
 */
export type Kategorie =
  | "akku_batterie"
  | "elektrogeraet"
  | "kuehl_waermegeraet"
  | "leuchtmittel"
  | "farbe_chemie"
  | "textil"
  | "moebel"
  | "medien"
  | "spielzeug"
  | "haushalt"
  | "verpackung"
  | "sonstiges";
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Zustand".
 */
export type Zustand = "neuwertig" | "gebraucht" | "beschaedigt" | "unklar";
export type EnthaeltAkku = boolean;
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Sicherheit".
 */
export type Sicherheit = "hoch" | "mittel" | "niedrig";
/**
 * Die Wege aus dem Abfall-ABC, zu festen Werten zusammengefasst.
 *
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Entsorgungsweg".
 */
export type Entsorgungsweg =
  | "restmuelltonne"
  | "biotonne"
  | "altpapiertonne"
  | "gelber_sack"
  | "wertstoffhof"
  | "schadstoffsammlung"
  | "metallabfuhr"
  | "deponie_brandholz"
  | "sperrmuellabholung"
  | "gruenabfuhr"
  | "altkleidersammlung"
  | "fachhandel"
  | "privater_entsorger";
export type Abfallart = string;
export type Entsorgungsweg1 = string;
export type Quelle = string;
export type Begruendung = string;
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Status".
 */
export type Status = "freigabe_moeglich" | "verweis" | "neues_foto";
export type Grund = string;
export type Regel = string | null;
export type Schluessel = string;
export type Id1 = string;
export type Freigegeben = boolean;
export type Url = string;
export type Schluessel1 = string;

export interface MinusEinsAPI {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Analyse".
 */
export interface Analyse {
  id: Id;
  erkennung: Erkennung;
  vorschlag: Vorschlag;
  pruefung: Pruefergebnis;
}
/**
 * Was auf dem Foto zu sehen ist. Noch kein Vorschlag, wohin damit.
 *
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Erkennung".
 */
export interface Erkennung {
  gegenstand: Gegenstand;
  kategorie: Kategorie;
  zustand: Zustand;
  enthaelt_akku: EnthaeltAkku;
  sicherheit: Sicherheit;
}
/**
 * Was der Agent vorschlägt. Wird vor der Anzeige von `pruefen` kontrolliert.
 *
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Vorschlag".
 */
export interface Vorschlag {
  aktion: Aktion;
  entsorgungsweg?: Entsorgungsweg | null;
  textstelle?: Textstelle | null;
  begruendung: Begruendung;
}
/**
 * Ein Treffer aus dem Abfall-ABC, auf den sich ein Vorschlag stützt.
 *
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Textstelle".
 */
export interface Textstelle {
  abfallart: Abfallart;
  entsorgungsweg: Entsorgungsweg1;
  quelle: Quelle;
}
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Pruefergebnis".
 */
export interface Pruefergebnis {
  status: Status;
  grund: Grund;
  regel?: Regel;
}
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "AnalyseAnfrage".
 */
export interface AnalyseAnfrage {
  schluessel: Schluessel;
}
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Entscheidung".
 */
export interface Entscheidung {
  id: Id1;
  freigegeben: Freigegeben;
}
/**
 * Signierte URL für den direkten Upload nach S3. Das Foto geht nie durch die Lambda.
 *
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "UploadZiel".
 */
export interface UploadZiel {
  url: Url;
  schluessel: Schluessel1;
}
