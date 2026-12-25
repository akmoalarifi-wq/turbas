import Constants from "expo-constants";
import type { Role } from "./api";

/** Which store app this build is: the customer app or the workshop/shop app. */
export const VARIANT: Role = Constants.expoConfig?.extra?.variant === "partner" ? "partner" : "customer";
export const IS_PARTNER_APP = VARIANT === "partner";
