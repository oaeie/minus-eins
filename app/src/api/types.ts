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
  | "glass_container"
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
export type Status = "approval_possible" | "confirmation_needed" | "referral" | "new_photo";
export type Reason = string;
export type Rule = string | null;
export type Question = string | null;
export type UploadId = string | null;
export type Description = string | null;
export type Id1 = string;
export type Id2 = string;
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "AnalysisStatus".
 */
export type AnalysisStatus = "pending" | "done" | "failed";
export type Code = string;
export type Retryable = boolean;
export type RetryAfterMs = number;
export type Id3 = string;
export type Approved = boolean;
export type Url = string;
export type UploadId1 = string;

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
  question?: Question;
}
/**
 * Exactly one of both: a photo the server issued the id for, or a description.
 *
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "AnalysisRequest".
 */
export interface AnalysisRequest {
  upload_id?: UploadId;
  description?: Description;
}
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "AnalysisStarted".
 */
export interface AnalysisStarted {
  id: Id1;
}
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "AnalysisState".
 */
export interface AnalysisState {
  id: Id2;
  status: AnalysisStatus;
  analysis?: Analysis | null;
  error?: ApiError | null;
  retry_after_ms?: RetryAfterMs;
}
/**
 * `retryable`: the same request may succeed later (busy, timeout), so the app offers it.
 *
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "ApiError".
 */
export interface ApiError {
  code: Code;
  retryable: Retryable;
}
/**
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "Decision".
 */
export interface Decision {
  id: Id3;
  approved: Approved;
}
/**
 * Presigned POST: `fields` carry the signed policy, e.g. size limit and content type.
 * They are sent first, the file last, as multipart/form-data.
 *
 * This interface was referenced by `MinusEinsAPI`'s JSON-Schema
 * via the `definition` "UploadTarget".
 */
export interface UploadTarget {
  url: Url;
  fields: Fields;
  upload_id: UploadId1;
}
export interface Fields {
  [k: string]: string;
}
