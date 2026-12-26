import { router, Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { I18nManager, Pressable, Text } from "react-native";
import { AuthProvider } from "../lib/auth";
import { C } from "../components/ui";

// Screens lay themselves out right-to-left (row-reverse, textAlign right), so keep the system
// layout direction fixed. Forcing RTL here would flip them back after the app's first restart.
I18nManager.allowRTL(false);
I18nManager.forceRTL(false);

/** Arabic back button on the right, as text so it always shows (also in the browser demo). */
function Back() {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel="رجوع" hitSlop={12}
      onPress={() => (router.canGoBack() ? router.back() : router.replace("/"))}>
      <Text style={{ color: C.brand, fontSize: 17 }}>رجوع ›</Text>
    </Pressable>
  );
}

export default function RootLayout() {
  return (
    <AuthProvider>
      <StatusBar style="dark" />
      <Stack screenOptions={{ headerTintColor: C.brand, headerTitleAlign: "center", contentStyle: { backgroundColor: C.bg },
        headerBackVisible: false, headerRight: () => <Back /> }}>
        <Stack.Screen name="index" options={{ headerShown: false }} />
        <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
        <Stack.Screen name="login" options={{ title: "تسجيل الدخول", headerRight: () => null }} />
        <Stack.Screen name="car-setup" options={{ title: "بيانات سيارتك" }} />
        <Stack.Screen name="workshops" options={{ title: "الورش" }} />
        <Stack.Screen name="service/[id]" options={{ title: "الأسعار" }} />
        <Stack.Screen name="products/[kind]" options={{ title: "المنتجات" }} />
        <Stack.Screen name="order/new" options={{ title: "تأكيد الطلب" }} />
        <Stack.Screen name="order/[id]" options={{ title: "الطلب" }} />
        <Stack.Screen name="chat/[id]" options={{ title: "المحادثة" }} />
        <Stack.Screen name="support" options={{ title: "الدعم الفني" }} />
        <Stack.Screen name="cars" options={{ title: "سياراتي" }} />
        <Stack.Screen name="invoice/[id]" options={{ title: "الفاتورة" }} />
        <Stack.Screen name="wallet" options={{ title: "المحفظة" }} />
        <Stack.Screen name="payouts" options={{ title: "مستحقاتي" }} />
        <Stack.Screen name="genuine" options={{ title: "القطع الأصلية" }} />
        <Stack.Screen name="maintenance" options={{ title: "صياناتي" }} />
        <Stack.Screen name="+not-found" options={{ headerShown: false }} />
      </Stack>
    </AuthProvider>
  );
}
