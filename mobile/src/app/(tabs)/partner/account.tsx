import { router } from "expo-router";
import { ScrollView, View } from "react-native";
import { useAuth } from "../../../lib/auth";
import { C, Card, T, Title } from "../../../components/ui";
import { openPrivacy, Row } from "../account";

const KIND: Record<string, string> = { workshop: "ورشة", parts: "قطع غيار", tires: "كفرات", batteries: "بطاريات", oils: "زيوت" };

export default function PartnerAccount() {
  const { partner, signOut } = useAuth();
  if (!partner) return null;
  return (
    <ScrollView contentContainerStyle={{ padding: 16 }}>
      <Title>{partner.name}</Title>
      <Card>
        <T>{KIND[partner.kind] ?? partner.kind} · الكود {partner.code}</T>
        <T muted>تقييمك بترباس {partner.app_rating ?? "—"} ({partner.reviews} تقييم) · قوقل {partner.google_rating ?? "—"}</T>
        <T muted>العملاء يشوفون الكود والتقييم بس، ما يشوفون اسمك ولا رقمك.</T>
      </Card>
      <View style={{ borderRadius: 12, overflow: "hidden", borderWidth: 1, borderColor: C.border, marginTop: 8 }}>
        <Row icon="💰" label="مستحقاتي" onPress={() => router.push("/payouts")} />
        {partner.kind !== "workshop" && <Row icon="✅" label="القطع الأصلية وفواتير الوكيل" onPress={() => router.push("/genuine")} />}
        <Row icon="🛟" label="الدعم الفني" onPress={() => router.push("/support")} />
        <Row icon="🔒" label="سياسة الخصوصية" onPress={openPrivacy} />
        <Row icon="↩️" label="تسجيل خروج" onPress={async () => { await signOut(); router.replace("/login"); }} />
      </View>
    </ScrollView>
  );
}
