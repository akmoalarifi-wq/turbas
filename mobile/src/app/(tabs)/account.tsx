import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { Alert, Linking, Platform, Pressable, ScrollView, Text, View } from "react-native";
import { api, API_URL, DEMO, sar } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { Button, C, Card, ErrorText, Input, T, Title } from "../../components/ui";

type Points = { balance: number; tier_name: string; annual_spend: number; next_at: number | null; earn_rules: string;
  next_expiry: { points: number; on: string } | null; log: { points: number; reason: string; at: string }[] };
type Reward = { service_name: string; easy: boolean; points_per_sar: number };
type Car = { id: number; label: string; is_default: boolean };

/** One tappable line in a settings-style list. */
export function Row({ icon, label, onPress, danger }: { icon: string; label: string; onPress: () => void; danger?: boolean }) {
  return (
    <Pressable onPress={onPress} style={({ pressed }) => ({ flexDirection: "row-reverse", alignItems: "center", paddingVertical: 14,
      paddingHorizontal: 12, backgroundColor: pressed ? "#EEF3F8" : "#fff", borderBottomWidth: 1, borderColor: C.border })}>
      <Text style={{ fontSize: 18, marginLeft: 10 }}>{icon}</Text>
      <Text style={{ flex: 1, fontSize: 16, textAlign: "right", color: danger ? C.danger : C.text }}>{label}</Text>
      <Text style={{ color: C.muted, fontSize: 16 }}>‹</Text>
    </Pressable>
  );
}

export function confirmThen(title: string, body: string, yes: string, fn: () => void) {
  if (Platform.OS === "web") { if (globalThis.confirm?.(`${title}\n${body}`) ?? true) fn(); return; }
  Alert.alert(title, body, [{ text: "لا", style: "cancel" }, { text: yes, style: "destructive", onPress: fn }]);
}

export function openPrivacy() {
  if (DEMO) return router.push("/support");
  Linking.openURL(`${API_URL}/privacy`);
}

export default function Account() {
  const { me, signOut, refresh } = useAuth();
  const [pts, setPts] = useState<Points | null>(null);
  const [cars, setCars] = useState<Car[]>([]);
  const [rewards, setRewards] = useState<Reward[]>([]);
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [err, setErr] = useState<string | null>(null);

  useFocusEffect(useCallback(() => {
    api<Points>("/me/points").then(setPts);
    api<Car[]>("/me/cars").then((cs) => {
      setCars(cs);
      if (cs[0]) api<Reward[]>("/me/rewards", { query: { car_id: cs[0].id } }).then(setRewards);
    });
  }, []));

  const out = async () => { await signOut(); router.replace("/login"); };
  const del = () => confirmThen("حذف الحساب", "بنحذف رقمك واسمك وسياراتك نهائياً. متأكد؟", "احذف", async () => {
    try { await api("/me", { method: "DELETE" }); await out(); } catch (e: any) { setErr(e.message); }
  });

  return (
    <ScrollView contentContainerStyle={{ padding: 16 }}>
      {editing ? (
        <View>
          <Input placeholder="اسمك" value={name} onChangeText={setName} maxLength={80} />
          <Button title="حفظ" disabled={!name.trim()} onPress={async () => {
            await api("/me", { method: "PATCH", body: { name } }); await refresh(); setEditing(false);
          }} />
        </View>
      ) : (
        <Pressable onPress={() => { setName(me?.name ?? ""); setEditing(true); }}>
          <Title>{me?.name || "اكتب اسمك"} ✎</Title>
        </Pressable>
      )}
      <T muted>{me?.phone}</T>
      {pts && (
        <Card>
          <T bold>{pts.balance} نقطة · فئة {pts.tier_name}</T>
          <T muted>صرفك آخر 12 شهر {sar(pts.annual_spend)}{pts.next_at ? ` · باقي ${sar(pts.next_at - pts.annual_spend)} للفئة الجاية` : ""}</T>
          <T muted>{pts.earn_rules}. وتنتهي بعد سنتين.</T>
          {pts.next_expiry && <T muted>{pts.next_expiry.points} نقطة تنتهي يوم {pts.next_expiry.on}</T>}
          {pts.log.slice(0, 3).map((e, i) => <T key={i} muted>{e.points > 0 ? "+" : ""}{e.points} · {e.reason}</T>)}
        </Card>
      )}
      {rewards.some((r) => r.easy) && (
        <Card>
          <T bold>بدّل نقاطك بخدمة مجانية</T>
          <T muted>النقاط تغطي أجرة اليد كاملة. مثلاً تغيير زيت أجرته 20 ريال = {Math.round(20 * rewards[0].points_per_sar)} نقطة.</T>
          <View style={{ flexDirection: "row-reverse", flexWrap: "wrap" }}>
            {rewards.filter((r) => r.easy).map((r) => (
              <Text key={r.service_name} style={{ backgroundColor: "#EAF3EC", color: C.ok, borderRadius: 12, paddingHorizontal: 10,
                paddingVertical: 4, margin: 3, fontSize: 13 }}>{r.service_name}</Text>
            ))}
          </View>
          <T muted>تختار الخدمة من الورش، وبصفحة الطلب تضغط "استخدم النقاط".</T>
        </Card>
      )}
      <View style={{ borderRadius: 12, overflow: "hidden", borderWidth: 1, borderColor: C.border, marginTop: 8 }}>
        <Row icon="🚗" label={`سياراتي (${cars.length})`} onPress={() => router.push("/cars")} />
        <Row icon="🧾" label="صياناتي: كم كلّفت كل سيارة" onPress={() => router.push("/maintenance")} />
        <Row icon="💳" label={`المحفظة (${sar(me?.wallet ?? 0)})`} onPress={() => router.push("/wallet")} />
        <Row icon="🛟" label="الدعم الفني" onPress={() => router.push("/support")} />
        <Row icon="📋" label="طلباتي" onPress={() => router.navigate("/orders")} />
        <Row icon="🔒" label="سياسة الخصوصية" onPress={openPrivacy} />
        <Row icon="↩️" label="تسجيل خروج" onPress={out} />
        <Row icon="🗑️" label="حذف الحساب" danger onPress={del} />
      </View>
      <ErrorText msg={err} />
    </ScrollView>
  );
}
