/* Generated from src/api/schema.json by npm run types. Do not edit by hand. */

/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Action".
 */
export type Action = "sell" | "donate" | "dispose";
export type Id = string;
export type Item = string;
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Category".
 */
export type Category =
  | "battery"
  | "electrical_device"
  | "cooling_heating_device"
  | "lighting"
  | "paint_chemical"
  | "textile"
  | "furniture"
  | "media"
  | "toy"
  | "household"
  | "packaging"
  | "other";
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Condition".
 */
export type Condition = "like_new" | "used" | "damaged" | "unclear";
export type HasBattery = boolean;
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Confidence".
 */
export type Confidence = "high" | "medium" | "low";
export type MultipleItems = boolean;
/**
 * The routes from the city's waste guide, condensed to fixed values.
 *
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "DisposalRoute".
 */
export type DisposalRoute =
  | "residual_waste_bin"
  | "organic_bin"
  | "paper_bin"
  | "yellow_bag"
  | "recycling_center"
  | "hazardous_waste_collection"
  | "scrap_metal_collection"
  | "landfill_brandholz"
  | "bulky_waste_collection"
  | "green_waste_collection"
  | "used_clothing_collection"
  | "retailer"
  | "private_disposal_company";
export type WasteType = string;
export type Disposal = string;
export type Source = string;
export type Reasoning = string;
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Status".
 */
export type Status = "approval_possible" | "referral" | "new_photo";
export type Reason = string;
export type Rule = string | null;
export type Key = string;
export type Id1 = string;
export type Approved = boolean;
export type Url = string;
export type Key1 = string;

export interface MinusEinsAPI {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Analysis".
 */
export interface Analysis {
  id: Id;
  recognition: Recognition;
  proposal: Proposal;
  check: CheckResult;
}
/**
 * What the photo shows. Not yet a proposal where it should go.
 *
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Recognition".
 */
export interface Recognition {
  item: Item;
  category: Category;
  condition: Condition;
  has_battery: HasBattery;
  confidence: Confidence;
  multiple_items?: MultipleItems;
}
/**
 * What the agent proposes. `check` verifies it before it is shown.
 *
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Proposal".
 */
export interface Proposal {
  action: Action;
  disposal_route?: DisposalRoute | null;
  citation?: Citation | null;
  reasoning: Reasoning;
}
/**
 * An entry from the waste guide that a proposal relies on. Text stays in German.
 *
 * Written by the model, so `check` only trusts it after looking it up in the real guide.
 *
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Citation".
 */
export interface Citation {
  waste_type: WasteType;
  disposal: Disposal;
  source: Source;
}
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "CheckResult".
 */
export interface CheckResult {
  status: Status;
  reason: Reason;
  rule?: Rule;
}
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "AnalysisRequest".
 */
export interface AnalysisRequest {
  key: Key;
}
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Decision".
 */
export interface Decision {
  id: Id1;
  approved: Approved;
}
/**
 * Presigned URL for the direct upload to S3. The photo never passes through the Lambda.
 *
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "UploadTarget".
 */
export interface UploadTarget {
  url: Url;
  key: Key1;
}
