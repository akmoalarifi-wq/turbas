import { useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { ScrollView, Share, Text, View } from "react-native";
import { api, localDate, localTime, sar } from "../../lib/api";
import { Button, C, ErrorText, Loading, T } from "../../components/ui";
import { QR } from "../../components/qr";

type Line = { title: string; qty: number; amount: number };
type Invoice = { number: string; title: string; kind: string; seller_name: string; seller_vat: string; seller_cr: string;
  issued_at: string; order_id: number; car: string; payment_method: string; lines: Line[]; total_excl_vat: number;
  vat_rate: number; vat_amount: number; total: number; qr: string; platform: string };
const PAY: Record<string, string> = { cash: "كاش", wallet: "المحفظة", company: "حساب الشركة", mada: "مدى", stc_pay: "STC Pay", apple_pay: "Apple Pay", tamara: "تمارا", tabby: "تابي" };

function Row({ a, b, bold }: { a: string; b: string; bold?: boolean }) {
  return (
    <View style={{ flexDirection: "row-reverse", justifyContent: "space-between", paddingVertical: 4 }}>
      <Text style={{ textAlign: "right", flex: 1, fontWeight: bold ? "700" : "400", color: C.text }}>{a}</Text>
      <Text style={{ fontWeight: bold ? "700" : "400", color: C.text }}>{b}</Text>
    </View>
  );
}

/** The invoice of a completed order, as the customer and the workshop see it. */
export default function InvoiceScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [inv, setInv] = useState<Invoice | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api<Invoice>(`/orders/${id}/invoice`).then(setInv).catch((e) => setErr(e.message)); }, [id]);
  if (err) return <View style={{ padding: 16 }}><ErrorText msg={err} /></View>;
  if (!inv) return <Loading />;
  const date = `${localDate(inv.issued_at)} ${localTime(inv.issued_at)}`;
  const share = () => Share.share({ message: [
    `${inv.title} رقم ${inv.number}`, `البائع: ${inv.seller_name}${inv.seller_vat ? ` · الرقم الضريبي ${inv.seller_vat}` : ""}`,
    `التاريخ: ${date}`, ...inv.lines.map((l) => `${l.title}: ${l.amount.toFixed(2)} ريال`),
    inv.vat_amount ? `ضريبة القيمة المضافة 15%: ${inv.vat_amount.toFixed(2)} ريال` : "", `الإجمالي: ${inv.total.toFixed(2)} ريال`,
  ].filter(Boolean).join("\n") }).catch(() => {});

  return (
    <ScrollView contentContainerStyle={{ padding: 16 }}>
      <View style={{ backgroundColor: "#fff", borderRadius: 12, borderWidth: 1, borderColor: C.border, padding: 16 }}>
        <Text style={{ fontSize: 20, fontWeight: "700", textAlign: "center", color: C.text }}>{inv.title}</Text>
        <T muted style={{ textAlign: "center" }}>رقم {inv.number} · {date}</T>
        <View style={{ height: 1, backgroundColor: C.border, marginVertical: 10 }} />
        <T bold>{inv.seller_name}</T>
        {!!inv.seller_vat && <T muted>الرقم الضريبي: {inv.seller_vat}</T>}
        {!!inv.seller_cr && <T muted>السجل التجاري: {inv.seller_cr}</T>}
        <T muted>الطلب #{inv.order_id} · {inv.car}</T>
        <View style={{ height: 1, backgroundColor: C.border, marginVertical: 10 }} />
        {inv.lines.map((l, i) => <Row key={i} a={l.qty > 1 ? `${l.title} × ${l.qty}` : l.title} b={sar(l.amount)} />)}
        <View style={{ height: 1, backgroundColor: C.border, marginVertical: 10 }} />
        {inv.kind === "simplified_tax" ? (
          <>
            <Row a="المجموع بدون الضريبة" b={sar(inv.total_excl_vat)} />
            <Row a="ضريبة القيمة المضافة 15%" b={sar(inv.vat_amount)} />
          </>
        ) : <T muted>البائع غير مسجل بضريبة القيمة المضافة</T>}
        <Row a="الإجمالي" b={sar(inv.total)} bold />
        <T muted>طريقة الدفع: {PAY[inv.payment_method] ?? inv.payment_method}</T>
        {!!inv.qr && <View style={{ marginTop: 12 }}><QR value={inv.qr} /></View>}
        <T muted style={{ textAlign: "center", marginTop: 8 }}>{inv.platform}</T>
      </View>
      <Button title="مشاركة الفاتورة" onPress={share} />
    </ScrollView>
  );
}
