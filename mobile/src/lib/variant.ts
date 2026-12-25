import Constants from "expo-constants";
import type { Role } from "./api";

/** Which store app this build is: the customer app or the workshop/shop app.
 *  The browser demo sets EXPO_PUBLIC_APP_VARIANT at build time; store builds use app.config.js extra. */
const fromEnv = process.env.EXPO_PUBLIC_APP_VARIANT;
export const VARIANT: Role = (fromEnv ?? Constants.expoConfig?.extra?.variant) === "partner" ? "partner" : "customer";
export const IS_PARTNER_APP = VARIANT === "partner";
