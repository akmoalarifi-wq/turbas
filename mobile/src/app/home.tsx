import { router } from "expo-router";
import { useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { C, Card, Chip, Loading, Screen, T, Title } from "../components/ui";

type Home = { sections: { id: string; name: string; icon: string }[]; promotions: { id: number; title: string; body: string }[] };

export default function HomeScreen() {
  const { me, areaId, setAreaId } = useAuth();
  const [areas, setAreas] = useState<{ id: number; name: string }[]>([]);
  const [home, setHome] = useState<Home | null>(null);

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
          <Pressable onPress={() => router.push("/account")}>
            <Text style={{ color: C.brand }}>{me?.points ?? 0} نقطة · {me?.tier_name}</Text>
          </Pressable>
        </View>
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
        <Card onPress={() => router.push("/orders")}><T bold>طلباتي والمحادثات</T></Card>
      </ScrollView>
    </Screen>
  );
}
