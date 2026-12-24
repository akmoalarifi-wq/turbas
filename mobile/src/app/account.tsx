import { router } from "expo-router";
import { useEffect, useState } from "react";
import { Alert, ScrollView } from "react-native";
import { api, FUELS, sar } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Button, Card, ErrorText, Screen, T, Title } from "../components/ui";

type Points = { balance: number; tier_name: string; annual_spend: number; next_at: number | null;
  log: { points: number; reason: string; at: string }[] };
type Car = { id: number; year: number; cylinders: number; fuel: string; color: string };

export default function Account() {
  const { me, signOut } = useAuth();
  const [pts, setPts] = useState<Points | null>(null);
  const [cars, setCars] = useState<Car[]>([]);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api<Points>("/me/points").then(setPts);
    api<Car[]>("/me/cars").then(setCars);
  }, []);

  const del = () => Alert.alert("حذف الحساب", "بنحذف رقمك واسمك وسياراتك نهائياً. متأكد؟", [
    { text: "لا", style: "cancel" },
    { text: "احذف", style: "destructive", onPress: async () => {
      try { await api("/me", { method: "DELETE" }); await signOut(); router.replace("/login"); }
      catch (e: any) { setErr(e.message); }
    } },
  ]);

  return (
    <Screen>
      <ScrollView>
        <Title>{me?.name || "حسابي"}</Title>
        {pts && (
          <Card>
            <T bold>{pts.balance} نقطة · فئة {pts.tier_name}</T>
            <T muted>صرفك آخر 12 شهر {sar(pts.annual_spend)}{pts.next_at ? ` · باقي ${sar(pts.next_at - pts.annual_spend)} للفئة الجاية` : ""}</T>
            {pts.log.slice(0, 5).map((e, i) => <T key={i} muted>{e.points > 0 ? "+" : ""}{e.points} · {e.reason}</T>)}
          </Card>
        )}
        <T bold>سياراتي</T>
        {cars.map((c) => <Card key={c.id}><T>{c.year} · {c.cylinders} سلندر · {FUELS[c.fuel]} {c.color}</T></Card>)}
        <Button kind="ghost" title="أضف سيارة" onPress={() => router.push("/car-setup")} />
        <ErrorText msg={err} />
        <Button kind="ghost" title="تسجيل خروج" onPress={async () => { await signOut(); router.replace("/login"); }} />
        <Button kind="danger" title="حذف الحساب" onPress={del} />
      </ScrollView>
    </Screen>
  );
}
