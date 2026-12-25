import { useCallback, useState } from "react";
import { useFocusEffect } from "expo-router";
import { ScrollView, Text, View } from "react-native";
import { api, sar } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Button, C, Card, Chip, ErrorText, Input, Loading, T } from "../components/ui";

type Wallet = { balance: number; owner: string; bonus: { base: number; transfer: number; min: number }; note: string;
  entries: { amount: number; kind: string; note: string; at: string }[]; pending_topups: { id: number; amount: number; method: string }[] };
const KIND: Record<string, string> = { topup: "شحن", bonus: "زيادة من ترباس", spend: "طلب", refund: "إرجاع", payment: "سداد" };

/** المحفظة: prepaid credit with a bonus, for companies and individuals. */
export default function WalletScreen() {
  const { me, refresh } = useAuth();
  const [w, setW] = useState<Wallet | null>(null);
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState<"transfer" | "sadad">("transfer");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = async () => setW(await api<Wallet>("/me/wallet"));
  useFocusEffect(useCallback(() => { load(); }, []));
  if (!w) return <Loading />;
  const canTopup = w.owner === "user" || me?.company?.role === "manager";
  const n = Number(amount) || 0;
  const rate = n >= w.bonus.min ? w.bonus.transfer : w.bonus.base;
  const pct = (x: number) => `${Math.round(x * 100)}%`;
  return (
    <ScrollView contentContainerStyle={{ padding: 16 }}>
      <Card>
        <T muted>{w.owner === "company" ? `رصيد ${me?.company?.name ?? "الشركة"}` : "رصيدك"}</T>
        <Text style={{ fontSize: 28, fontWeight: "700", textAlign: "right", color: w.balance < 0 ? C.danger : C.text }}>{sar(w.balance)}</Text>
        {w.balance < 0 && <T muted>هذا المستحق على الشركة لين السداد آخر الشهر.</T>}
        <T muted>{w.note}</T>
      </Card>
      {canTopup && (
        <Card>
          <T bold>اشحن واكسب زيادة</T>
          <T muted>بالتحويل أو سداد: {pct(w.bonus.transfer)} زيادة من {sar(w.bonus.min)} وفوق، وأقل من كذا {pct(w.bonus.base)}.</T>
          <View style={{ flexDirection: "row-reverse", flexWrap: "wrap" }}>
            <Chip label="تحويل بنكي" on={method === "transfer"} onPress={() => setMethod("transfer")} />
            <Chip label="فاتورة سداد" on={method === "sadad"} onPress={() => setMethod("sadad")} />
            {["مدى", "Apple Pay", "STC Pay"].map((x) => <Chip key={x} label={`${x} (قريباً)`} onPress={() => {}} />)}
          </View>
          <View style={{ flexDirection: "row-reverse", flexWrap: "wrap" }}>
            {[500, 1000, 5000, 20000].map((v) => <Chip key={v} label={sar(v)} on={n === v} onPress={() => setAmount(String(v))} />)}
          </View>
          <Input placeholder="أو اكتب المبلغ" keyboardType="number-pad" value={amount} onChangeText={(v) => setAmount(v.replace(/\D/g, ""))} />
          {n >= 50 && <T>ينضاف لك {sar(n + n * rate)} ({sar(n * rate)} زيادة من ترباس)</T>}
          <ErrorText msg={err} />
          {!!msg && <T bold>{msg}</T>}
          <Button title="اطلب الشحن" disabled={n < 50} onPress={async () => {
            setErr(null); setMsg(null);
            try {
              const r = await api<{ how: string }>("/me/wallet/topup-request", { body: { amount: n, method } });
              setMsg(r.how); setAmount(""); await load(); await refresh();
            } catch (e: any) { setErr(e.message); }
          }} />
        </Card>
      )}
      {w.pending_topups.map((t) => <T key={t.id} muted>شحن {sar(t.amount)} ينتظر التأكيد</T>)}
      <T bold>الحركات</T>
      {w.entries.map((e, i) => (
        <View key={i} style={{ flexDirection: "row-reverse", justifyContent: "space-between", paddingVertical: 6, borderBottomWidth: 1, borderColor: C.border }}>
          <T>{KIND[e.kind] ?? e.kind}{e.note ? ` · ${e.note}` : ""}</T>
          <Text style={{ color: e.amount < 0 ? C.danger : C.ok }}>{e.amount > 0 ? "+" : ""}{e.amount.toFixed(2)}</Text>
        </View>
      ))}
      {w.entries.length === 0 && <T muted>ما فيه حركات للحين.</T>}
    </ScrollView>
  );
}
