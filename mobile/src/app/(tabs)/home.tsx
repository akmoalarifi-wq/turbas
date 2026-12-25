import { router, useFocusEffect } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";
import { api, sar } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { C, Card, Chip, Loading, Screen, T, Title } from "../../components/ui";

type Home = { sections: { id: string; name: string; icon: string }[]; promotions: { id: number; title: string; body: string }[] };

/** For people who don't know what's wrong: book a full check and describe what they notice. */
export function DiagnosisCard() {
  const go = async () => {
    const s = await api<{ id: number; name: string }[]>("/services", { query: { q: "فحص شامل" } });
    if (s[0]) router.push({ pathname: "/service/[id]", params: { id: s[0].id, name: s[0].name, diagnosis: "1" } });
  };
  return (
    <Pressable onPress={go} style={({ pressed }) => ({ backgroundColor: C.brand, borderRadius: 14, padding: 16, marginTop: 10,
      opacity: pressed ? 0.85 : 1 })}>
      <Text style={{ color: "#fff", fontSize: 17, fontWeight: "700", textAlign: "right" }}>🔍 ما تعرف وش المشكلة؟</Text>
      <Text style={{ color: "#DCEBF5", fontSize: 14, textAlign: "right", marginTop: 4 }}>
        اطلب فحص وتشخيص، واكتب وش تحس فيه بالسيارة، والورشة تحدد العطل وتعطيك السعر قبل أي إصلاح.
      </Text>
    </Pressable>
  );
}

export default function HomeScreen() {
  const { me, areaId, setAreaId } = useAuth();
  const [areas, setAreas] = useState<{ id: number; name: string }[]>([]);
  const [home, setHome] = useState<Home | null>(null);
  const [car, setCar] = useState<{ label: string } | null>(null);
  useFocusEffect(useCallback(() => { api<{ label: string }[]>("/me/cars").then((c) => setCar(c[0] ?? null)); }, []));

  useEffect(() => {
    api("/areas").then((a) => { setAreas(a); if (!areaId && a[0]) setAreaId(a[0].id); });
    api<Home>("/home").then(setHome);
  }, []);

  if (!home) return <Loading />;
  const open = (id: string) => router.push(id === "workshop" ? "/workshops" : { pathname: "/products/[kind]", params: { kind: id } });

  return (
    <Screen>
      <ScrollView>
        <View style={{ flexDirection: "row-reverse", justifyContent: "space-between", alignItems: "center" }}>
          <Title>هلا {me?.name || ""}</Title>
          <Pressable onPress={() => router.navigate("/account")}>
            <Text style={{ color: C.brand }}>{me?.points ?? 0} نقطة · {me?.tier_name}</Text>
          </Pressable>
        </View>
        {!!me?.suspended_until && (
          <Card>
            <T bold>حسابك موقوف عن الطلبات لين {me.suspended_until.slice(0, 10)}</T>
            <T muted>بسبب عدم الحضور لأكثر من موعد. لو فيه خطأ كلمنا من الدعم الفني.</T>
          </Card>
        )}
        <Pressable onPress={() => router.push("/cars")} style={{ flexDirection: "row-reverse", alignItems: "center", backgroundColor: "#fff",
          borderRadius: 12, borderWidth: 1, borderColor: C.border, padding: 12, marginBottom: 8 }}>
          <Text style={{ fontSize: 20, marginLeft: 8 }}>🚗</Text>
          <View style={{ flex: 1 }}>
            <Text style={{ color: C.muted, fontSize: 12, textAlign: "right" }}>الأسعار لسيارتك</Text>
            <Text style={{ fontSize: 16, fontWeight: "600", textAlign: "right" }}>{car?.label ?? "أضف سيارتك"}</Text>
          </View>
          <Text style={{ color: C.brand }}>سياراتي ‹</Text>
        </Pressable>
        <Pressable onPress={() => router.push("/wallet")} style={{ flexDirection: "row-reverse", alignItems: "center", backgroundColor: "#fff",
          borderRadius: 12, borderWidth: 1, borderColor: C.border, padding: 12, marginBottom: 8 }}>
          <Text style={{ fontSize: 20, marginLeft: 8 }}>💳</Text>
          <View style={{ flex: 1 }}>
            <Text style={{ color: C.muted, fontSize: 12, textAlign: "right" }}>{me?.company ? `رصيد ${me.company.name}` : "رصيدك"}</Text>
            <Text style={{ fontSize: 16, fontWeight: "600", textAlign: "right" }}>{sar(me?.wallet ?? 0)}</Text>
          </View>
          <Text style={{ color: C.brand }}>المحفظة ‹</Text>
        </Pressable>
        <T bold>المنطقة الصناعية</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap" }}>
          {areas.map((a) => <Chip key={a.id} label={a.name} on={areaId === a.id} onPress={() => setAreaId(a.id)} />)}
        </View>
        {home.promotions.length > 0 && (
          <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginVertical: 8 }}>
            {home.promotions.map((p) => (
              <View key={p.id} style={{ width: 260, marginLeft: 8 }}>
                <Card><T bold>{p.title}</T><T muted>{p.body}</T></Card>
              </View>
            ))}
          </ScrollView>
        )}
        <DiagnosisCard />
        <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", marginTop: 8 }}>
          {home.sections.map((s) => (
            <Pressable key={s.id} onPress={() => open(s.id)}
              style={{ width: "48%", backgroundColor: "#fff", borderRadius: 14, padding: 18, marginBottom: 12,
                alignItems: "center", borderWidth: 1, borderColor: C.border }}>
              <Text style={{ fontSize: 34 }}>{s.icon}</Text>
              <Text style={{ fontSize: 16, fontWeight: "600", marginTop: 6 }}>{s.name}</Text>
            </Pressable>
          ))}
        </View>
      </ScrollView>
    </Screen>
  );
}
