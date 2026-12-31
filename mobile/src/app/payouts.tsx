import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { ScrollView, Text, View } from "react-native";
import { api, localDate, sar } from "../lib/api";
import { C, Card, Loading, T } from "../components/ui";

type Line = { order_id: number; title: string; total: number; tow_fee: number; paid_to: string; commission: number; loyalty: number;
  points_payout: number; net: number; held: boolean; objection_open: boolean; release_at: string | null; status: string };
type Statement = { due_to_partner: number; due_from_partner: number; held: number; paid_to_partner: number; received_from_partner: number;
  balance: number; penalties: number; lines: Line[]; settlements: { amount: number; note: string; at: string }[] };

/** مستحقاتي: what Terbas owes the partner, what the partner owes Terbas, and what's held while customers can object. */
export default function Payouts() {
  const [s, setS] = useState<Statement | null>(null);
  useFocusEffect(useCallback(() => { api<Statement>("/partner/payouts").then(setS); }, []));
  if (!s) return <Loading />;
  const owed = s.balance >= 0;
  return (
    <ScrollView contentContainerStyle={{ padding: 16 }}>
      <Card>
        <T muted>{owed ? "لك عند ترباس" : "عليك لترباس"}</T>
        <Text style={{ fontSize: 28, fontWeight: "700", textAlign: "right", color: owed ? C.ok : C.danger }}>{sar(Math.abs(s.balance))}</Text>
        {s.held !== 0 && <T muted>ومحجوز {sar(Math.abs(s.held))} لين تخلص مدة اعتراض العملاء (3 أيام للشغل، 7 للقطع).</T>}
        {s.penalties > 0 && <T>غرامات: {sar(s.penalties)}</T>}
      </Card>
      <T muted>الشغل المدفوع كاش: الفلوس عندك، وعليك عمولة ترباس ونصيب الولاء. المدفوع من المحفظة أو الشركة أو البطاقة: الفلوس عند ترباس، ولك الباقي. فلوس السطحة مو من مبيعاتك.</T>
      <T bold>الطلبات</T>
      {s.lines.map((l) => (
        <Card key={l.order_id} onPress={() => router.push({ pathname: "/order/[id]", params: { id: l.order_id } })}>
          <View style={{ flexDirection: "row-reverse", justifyContent: "space-between" }}>
            <T bold>#{l.order_id} · {l.title}</T>
            <Text style={{ color: l.net < 0 ? C.danger : C.ok }}>{l.net > 0 ? "+" : ""}{l.net.toFixed(2)}</Text>
          </View>
          <T muted>
            {l.status === "refunded" ? "مسترجع للعميل" : l.status === "cancelled" ? "ملغي، ومبلغه يرجع للعميل" : l.held ? (l.objection_open ? "اعتراض مفتوح" : `محجوز لين ${localDate(l.release_at!)}`) : "مستحق"}
            {" · "}{l.paid_to === "partner" ? "استلمت كاش" : "استلمته ترباس"} · العمولة {sar(l.commission)}
            {l.points_payout ? ` · عن النقاط ${sar(l.points_payout)}` : ""}{l.tow_fee ? ` · سطحة ${sar(l.tow_fee)} مو لك` : ""}
          </T>
        </Card>
      ))}
      {s.lines.length === 0 && <T muted>ما فيه طلبات مكتملة للحين.</T>}
      {s.settlements.length > 0 && <T bold>الدفعات</T>}
      {s.settlements.map((x, i) => (
        <T key={i} muted>{localDate(x.at)} · {x.amount > 0 ? `حولنا لك ${sar(x.amount)}` : `استلمنا منك ${sar(-x.amount)}`}{x.note ? ` · ${x.note}` : ""}</T>
      ))}
    </ScrollView>
  );
}
