import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { I18nManager } from "react-native";
import { AuthProvider } from "../lib/auth";
import { C } from "../components/ui";

// Screens lay themselves out right-to-left (row-reverse, textAlign right), so keep the system
// layout direction fixed. Forcing RTL here would flip them back after the app's first restart.
I18nManager.allowRTL(false);
I18nManager.forceRTL(false);

export default function RootLayout() {
  return (
    <AuthProvider>
      <StatusBar style="dark" />
      <Stack screenOptions={{ headerTintColor: C.brand, headerTitleAlign: "center", contentStyle: { backgroundColor: C.bg } }}>
        <Stack.Screen name="index" options={{ headerShown: false }} />
        <Stack.Screen name="login" options={{ title: "تسجيل الدخول", headerBackVisible: false }} />
        <Stack.Screen name="car-setup" options={{ title: "بيانات سيارتك" }} />
        <Stack.Screen name="home" options={{ title: "ترباس", headerBackVisible: false }} />
        <Stack.Screen name="workshops" options={{ title: "الورش" }} />
        <Stack.Screen name="service/[id]" options={{ title: "الأسعار" }} />
        <Stack.Screen name="products/[kind]" options={{ title: "المنتجات" }} />
        <Stack.Screen name="order/new" options={{ title: "تأكيد الطلب" }} />
        <Stack.Screen name="order/[id]" options={{ title: "الطلب" }} />
        <Stack.Screen name="orders" options={{ title: "طلباتي" }} />
        <Stack.Screen name="account" options={{ title: "حسابي" }} />
        <Stack.Screen name="partner/index" options={{ title: "لوحة الشريك", headerBackVisible: false }} />
        <Stack.Screen name="partner/offers" options={{ title: "أسعار خدماتي" }} />
        <Stack.Screen name="partner/products" options={{ title: "منتجاتي" }} />
      </Stack>
    </AuthProvider>
  );
}
