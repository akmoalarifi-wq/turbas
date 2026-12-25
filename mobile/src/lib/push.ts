import Constants from "expo-constants";
import * as Device from "expo-device";
import * as Notifications from "expo-notifications";
import { Platform } from "react-native";
import { api } from "./api";

if (Platform.OS !== "web") {
  Notifications.setNotificationHandler({
    handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: true, shouldSetBadge: false }),
  });
}

let current = "";
/** This device's token, so signing out can stop its notifications. */
export const pushToken = () => current;

/** Ask for permission and send this device's push token to the server. Never throws. */
export async function registerForPush() {
  try {
    if (Platform.OS === "web" || !Device.isDevice) return;
    if (Platform.OS === "android") {
      await Notifications.setNotificationChannelAsync("orders", { name: "الطلبات", importance: Notifications.AndroidImportance.HIGH });
    }
    let { status } = await Notifications.getPermissionsAsync();
    if (status !== "granted") status = (await Notifications.requestPermissionsAsync()).status;
    if (status !== "granted") return;
    const projectId = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
    if (!projectId) return; // set once the Expo (EAS) project exists
    const { data } = await Notifications.getExpoPushTokenAsync({ projectId });
    current = data;
    await api("/push-token", { body: { token: data } });
  } catch {
    // notifications are optional
  }
}
