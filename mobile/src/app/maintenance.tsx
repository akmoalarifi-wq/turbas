import { router } from "expo-router";
import { useEffect, useState } from "react";
import { ScrollView, Text, View } from "react-native";
import { api, localDate, sar } from "../lib/api";
import { C, Card, Loading, T, Title } from "../components/ui";

export type Summary = { total: number; cars: { car_id: number; label: string; plate: string; total: number; count: number; last_at: string | null }[];
  systems: { name: string; total: number }[]; timeline: { order_id: number; car_id: number; title: string; system: string; cost: number; paid: number; at: string }[] };

/** Bars of cost per car and per system, then the history. Used for people and fleets. */
export function MaintenanceView({ m }: { m: Summary }) {
  const maxSys = Math.max(1, ...m.systems.map((x) => x.total));
  const label = (id: number) => m.cars.find((c) => c.car_id === id)?.label ?? "";
  return (
    <>
      <Card>
        <T muted>إجمالي الصيانة</T>
        <Text style={{ fontSize: 26, fontWeight: "700", textAlign: "right", color: C.text }}>{sar(m.total)}</Text>
      </Card>
      <T bold>كل سيارة كم كلّفت</T>
      {m.cars.map((c) => (
        <Card key={c.car_id}>
          <View style={{ flexDirection: "row-reverse", justifyContent: "space-between" }}>
            <T bold>🚗 {c.label}{c.plate ? ` · ${c.plate}` : ""}</T>
            <T bold>{sar(c.total)}</T>
          </View>
          <T muted>{c.count} صيانة{c.last_at ? ` · آخر وحدة ${localDate(c.last_at)}` : ""}</T>
        </Card>
      ))}
      {m.systems.length > 0 && <T bold>حسب القسم</T>}
      {m.systems.map((s) => (
        <View key={s.name} style={{ marginVertical: 4 }}>
          <View style={{ flexDirection: "row-reverse", justifyContent: "space-between" }}>
            <T>{s.name}</T><T>{sar(s.total)}</T>
          </View>
          <View style={{ height: 8, backgroundColor: C.border, borderRadius: 4, overflow: "hidden", flexDirection: "row-reverse" }}>
            <View style={{ width: `${(100 * s.total) / maxSys}%`, backgroundColor: C.brand }} />
          </View>
        </View>
      ))}
      {m.timeline.length > 0 && <T bold>السجل</T>}
      {m.timeline.map((t) => (
        <Card key={t.order_id} onPress={() => router.push({ pathname: "/order/[id]", params: { id: t.order_id } })}>
          <View style={{ flexDirection: "row-reverse", justifyContent: "space-between" }}>
            <T bold>{t.title}</T><T>{sar(t.cost)}</T>
          </View>
          <T muted>{t.at && localDate(t.at)} · {t.system} · {label(t.car_id)}</T>
        </Card>
      ))}
      {m.timeline.length === 0 && <T muted>ما فيه صيانات مكتملة للحين. أول ما تخلص طلب يطلع هنا كم كلّف.</T>}
    </>
  );
}

export default function Maintenance() {
  const [m, setM] = useState<Summary | null>(null);
  useEffect(() => { api<Summary>("/me/maintenance").then(setM); }, []);
  if (!m) return <Loading />;
  return <ScrollView contentContainerStyle={{ padding: 16 }}><Title>صياناتي</Title><MaintenanceView m={m} /></ScrollView>;
}
