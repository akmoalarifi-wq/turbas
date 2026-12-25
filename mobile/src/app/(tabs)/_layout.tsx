import { Tabs } from "expo-router";
import { Text } from "react-native";
import { useAuth } from "../../lib/auth";
import { IS_PARTNER_APP } from "../../lib/variant";
import { C } from "../../components/ui";

const icon = (e: string) => ({ focused }: { focused: boolean }) => <Text style={{ fontSize: 20, opacity: focused ? 1 : 0.55 }}>{e}</Text>;

/** Bottom tabs. Declared right-to-left so the first tab sits on the right. */
export default function TabsLayout() {
  const { partner, me } = useAuth();
  const shop = partner && partner.kind !== "workshop";
  const hide = { href: null } as const;
  return (
    <Tabs screenOptions={{ headerTitleAlign: "center", headerTintColor: C.brand, tabBarActiveTintColor: C.brand,
      tabBarLabelStyle: { fontSize: 12 }, sceneStyle: { backgroundColor: C.bg } }}>
      {/* customer app */}
      <Tabs.Screen name="account" options={IS_PARTNER_APP ? hide : { title: "حسابي", tabBarIcon: icon("👤") }} />
      <Tabs.Screen name="company" options={!IS_PARTNER_APP && me?.company ? { title: "شركتي", tabBarIcon: icon("🏢") } : hide} />
      <Tabs.Screen name="chats" options={{ title: "المحادثات", tabBarIcon: icon("💬") }} />
      <Tabs.Screen name="orders" options={IS_PARTNER_APP ? hide : { title: "طلباتي", tabBarIcon: icon("📋") }} />
      <Tabs.Screen name="home" options={IS_PARTNER_APP ? hide : { title: "ترباس", tabBarLabel: "الرئيسية", tabBarIcon: icon("🏠") }} />
      {/* partner app */}
      <Tabs.Screen name="partner/account" options={IS_PARTNER_APP ? { title: "حسابي", tabBarIcon: icon("👤") } : hide} />
      <Tabs.Screen name="partner/products" options={IS_PARTNER_APP && shop ? { title: "منتجاتي", tabBarIcon: icon("📦") } : hide} />
      <Tabs.Screen name="partner/offers" options={IS_PARTNER_APP && !shop ? { title: "أسعاري", tabBarIcon: icon("🏷️") } : hide} />
      <Tabs.Screen name="partner/index" options={IS_PARTNER_APP ? { title: "الطلبات", tabBarIcon: icon("📋") } : hide} />
    </Tabs>
  );
}
