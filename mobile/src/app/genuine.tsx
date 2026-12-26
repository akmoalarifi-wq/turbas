import { useFocusEffect } from "expo-router";
import * as ImagePicker from "expo-image-picker";
import { useCallback, useState } from "react";
import { Platform, ScrollView, View } from "react-native";
import { api, uploadImage } from "../lib/api";
import { Button, Card, Chip, ErrorText, Input, Loading, T } from "../components/ui";

type G = { terms: string[]; accepted_at: string | null;
  products: { id: number; name: string; part_number: string; listed_genuine: boolean; genuine_left: number }[];
  invoices: { id: number; product_id: number; supplier_name: string; quantity: number; status: string; note: string }[] };
const ST: Record<string, string> = { pending: "تراجعها ترباس", approved: "معتمدة", rejected: "مرفوضة" };

/** القطع الأصلية: the shop accepts the terms, then backs each genuine part with the dealer's invoice. */
export default function Genuine() {
  const [g, setG] = useState<G | null>(null);
  const [pick, setPick] = useState<number | null>(null);
  const [qty, setQty] = useState("");
  const [supplier, setSupplier] = useState("");
  const [vat, setVat] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const load = async () => setG(await api<G>("/partner/genuine"));
  useFocusEffect(useCallback(() => { load(); }, []));
  if (!g) return <Loading />;
  if (!g.accepted_at) {
    return (
      <ScrollView contentContainerStyle={{ padding: 16 }}>
        <T bold>شروط بيع القطع الأصلية</T>
        {g.terms.map((t, i) => <T key={i}>{i + 1}. {t}</T>)}
        <T muted>لين توافق، أي قطعة تعرضها ينعرض تجاري.</T>
        <ErrorText msg={err} />
        <Button title="أوافق على الشروط" onPress={async () => {
          try { await api("/partner/genuine/terms", { method: "POST" }); await load(); } catch (e: any) { setErr(e.message); }
        }} />
      </ScrollView>
    );
  }
  const send = async () => {
    setErr(null); setMsg(null);
    const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 0.7 });
    if (r.canceled) return;
    try {
      await uploadImage("/partner/genuine/invoices", r.assets[0].uri, r.assets[0].mimeType ?? "image/jpeg",
        { product_id: String(pick), quantity: qty, supplier_name: supplier.trim(), supplier_vat: vat.trim() });
      setMsg("وصلتنا الفاتورة، وترباس تراجعها."); setQty(""); setPick(null); await load();
    } catch (e: any) { setErr(e.message); }
  };
  return (
    <ScrollView contentContainerStyle={{ padding: 16 }}>
      <T muted>كل قطعة أصلية تحتاج فاتورة شرائها من الوكيل أو موزع معتمد. تبيع أصلي بقد كمية الفاتورة، والزايد ينعرض تجاري.</T>
      {g.products.filter((p) => p.listed_genuine).map((p) => (
        <Card key={p.id}>
          <T bold>{p.name}{p.part_number ? ` · ${p.part_number}` : ""}</T>
          <T muted>{p.genuine_left > 0 ? `باقي ${p.genuine_left} تنباع أصلي` : "تنعرض تجاري لين تنعتمد فاتورة"}</T>
          {g.invoices.filter((i) => i.product_id === p.id).map((i) => (
            <T key={i.id} muted>فاتورة {i.supplier_name} · {i.quantity} · {ST[i.status]}{i.note ? ` · ${i.note}` : ""}</T>
          ))}
          <Chip label="أرفع فاتورة لهالقطعة" on={pick === p.id} onPress={() => setPick(p.id)} />
        </Card>
      ))}
      {g.products.filter((p) => p.listed_genuine).length === 0 && <T muted>ما عندك قطع معروضة "أصلي". غيّر درجة القطعة من منتجاتك.</T>}
      {pick !== null && (
        <Card>
          <Input placeholder="الكمية بالفاتورة" keyboardType="number-pad" value={qty} onChangeText={(v) => setQty(v.replace(/\D/g, ""))} />
          <Input placeholder="اسم الوكيل أو الموزع" value={supplier} onChangeText={setSupplier} maxLength={120} />
          <Input placeholder="رقمه الضريبي (من الفاتورة)" keyboardType="number-pad" value={vat} onChangeText={(v) => setVat(v.replace(/\D/g, "").slice(0, 15))} />
          <Button title={Platform.OS === "web" ? "اختر صورة الفاتورة" : "صوّر الفاتورة"} disabled={!(Number(qty) > 0) || supplier.trim().length < 2} onPress={send} />
        </Card>
      )}
      <ErrorText msg={err} />
      {!!msg && <T bold>{msg}</T>}
      <View style={{ height: 24 }} />
    </ScrollView>
  );
}
