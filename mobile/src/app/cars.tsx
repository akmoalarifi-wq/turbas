import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";
import { api, FUELS } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Button, C, Card, ErrorText, Loading, T } from "../components/ui";
import { confirmThen } from "./(tabs)/account";

export type MyCar = { id: number; label: string; is_default: boolean; fuel: string; color: string; plate?: string; company?: boolean };

/** سياراتي: all the customer's cars. The main car is the one prices are shown for. */
export default function Cars() {
  const { refresh } = useAuth();
  const [cars, setCars] = useState<MyCar[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = async () => setCars(await api<MyCar[]>("/me/cars"));
  useFocusEffect(useCallback(() => { load(); }, []));

  const act = async (fn: () => Promise<unknown>) => { setErr(null); try { await fn(); await load(); await refresh(); } catch (e: any) { setErr(e.message); } };
  if (!cars) return <Loading />;
  return (
    <ScrollView contentContainerStyle={{ padding: 16 }}>
      <T muted>الأسعار تطلع لك حسب سيارتك الأساسية، وتقدر تختار سيارة ثانية وقت الطلب.</T>
      {cars.map((c) => (
        <Card key={c.id} onPress={() => !c.is_default && act(() => api(`/me/cars/${c.id}/default`, { method: "POST" }))}>
          <View style={{ flexDirection: "row-reverse", justifyContent: "space-between", alignItems: "center" }}>
            <View style={{ flex: 1 }}>
              <T bold>🚗 {c.label}</T>
              <T muted>{FUELS[c.fuel] ?? c.fuel}{c.color ? ` · ${c.color}` : ""}{c.plate ? ` · ${c.plate}` : ""}{c.company ? " · سيارة الشركة" : ""}</T>
            </View>
            {c.is_default
              ? <Text style={{ color: C.ok, fontWeight: "700" }}>✓ الأساسية</Text>
              : <Text style={{ color: C.brand }}>خلها الأساسية</Text>}
          </View>
          <Pressable hitSlop={8} onPress={() => confirmThen("حذف السيارة", c.label, "احذف", () => act(() => api(`/me/cars/${c.id}`, { method: "DELETE" })))}>
            <Text style={{ color: C.danger, textAlign: "right", marginTop: 6 }}>حذف</Text>
          </Pressable>
        </Card>
      ))}
      {cars.length === 0 && <T muted>ما سجلت سيارة للحين.</T>}
      <ErrorText msg={err} />
      <Button title="+ أضف سيارة" onPress={() => router.push("/car-setup")} />
    </ScrollView>
  );
}
